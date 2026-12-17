// Compare two incremental readers of one UTF-8 text stream. A leading
// U+FEFF is a signature. Every later U+FEFF belongs to the document.
import { isUtf8 } from 'node:buffer';
import { StringDecoder } from 'node:string_decoder';

// Validate the entire byte sequence, never individual fragments. Empty text
// is valid. The size bound is the public MoonProbe input limit.
export function domain(bytes) {
  return bytes instanceof Uint8Array && !bytes.buffer.detached && bytes.length <= 4096 && isUtf8(bytes);
}

function read(bytes, cuts, repair) {
  if (!domain(bytes)) throw new RangeError('Expected up to 4096 bytes of valid UTF-8');
  if (!Array.isArray(cuts)) throw new TypeError('Expected an array of byte offsets');
  const reference = new StringDecoder('utf8');
  const decoder = repair ? new TextDecoder('utf-8', { ignoreBOM: true }) : new TextDecoder();
  let expected = '';
  let value = '';
  let first = true;

  function deliver(text) {
    // A fragment ending inside a scalar may have delivered no characters.
    // Consume the start-of-document decision on the first real character,
    // even if that entire delivery consists of the signature.
    if (repair && first && text.length) {
      first = false;
      if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    }
    value += text;
  }

  let start = 0;
  function feed(end) {
    const block = bytes.subarray(start, end);
    expected += reference.write(block);
    deliver(decoder.decode(block, { stream: true }));
    start = end;
  }
  for (const end of cuts) {
    if (!Number.isInteger(end) || end <= start || end >= bytes.length)
      throw new RangeError('Expected increasing interior byte offsets');
    feed(end);
  }
  feed(bytes.length);
  expected += reference.end();
  deliver(decoder.decode());

  // StringDecoder preserves all marks. Apply the file policy once to the
  // assembled reference. Only compare content, not per-call delivery timing.
  expected = expected.replace(/^\uFEFF/u, '');
  return { code: value === expected ? 'OK' : 'DECODE_MISMATCH', value, events: [expected] };
}

export function observe(bytes, cuts) {
  return read(bytes, cuts, false);
}

export function fixed(bytes, cuts) {
  return read(bytes, cuts, true);
}

// The specification consumes the complete input once, without consulting the
// implementation under test or using its streaming state.
export const reference = {
  id:'utf8/single-leading-bom/v1', domain,
  expected(bytes) {
    const value=Buffer.from(bytes).toString('utf8').replace(/^\uFEFF/u,'');
    return {code:'OK',value,events:[value]};
  }
};
