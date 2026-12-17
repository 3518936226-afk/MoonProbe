// One real WHATWG stream per observation, with backpressure. The one-shot
// reference uses the complete, already validated document and no stream.
import { isUtf8 } from 'node:buffer';

export function domain(bytes) {
  return bytes instanceof Uint8Array && !bytes.buffer.detached && bytes.length <= 4096 && isUtf8(bytes);
}

async function read(bytes, cuts, signal, repair) {
  signal?.throwIfAborted();
  if (!domain(bytes)) throw new RangeError('Expected a valid UTF-8 document of up to 4096 bytes');
  if (!Array.isArray(cuts)) throw new TypeError('Expected an array of cuts');
  const ends = cuts.slice();
  let at = 0;
  for (const end of ends) {
    if (!Number.isInteger(end) || end <= at || end >= bytes.length)
      throw new RangeError('Expected increasing interior byte offsets');
    at = end;
  }
  const data = Uint8Array.from(bytes);
  const expected = Buffer.from(data).toString('utf8').replace(/^\uFEFF/u, '');
  ends.push(data.length);
  at = 0;
  let i = 0;
  const source = new ReadableStream({
    pull(controller) {
      const stop = ends[i++];
      controller.enqueue(data.subarray(at,stop));
      at = stop;
      if (i === ends.length) controller.close();
    }
  });
  const decoder = new TextDecoderStream('utf-8', {fatal:true,ignoreBOM:repair});
  let value = '';
  let first = true;
  for await (let part of source.pipeThrough(decoder, { signal })) {
    signal?.throwIfAborted();
    // Consume an initial signature only once, on the first nonempty text.
    // Do not reset the decision when the signature is the entire first part.
    if (repair && first && part.length) {
      first = false;
      if (part.charCodeAt(0) === 0xfeff) part = part.slice(1);
    }
    value += part;
  }
  signal?.throwIfAborted();
  return {code:value === expected ? 'OK' : 'DECODE_MISMATCH', value, events:[expected]};
}

export function observe(bytes, cuts, signal) {
  return read(bytes, cuts, signal, false);
}

export function fixed(bytes, cuts, signal) {
  return read(bytes, cuts, signal, true);
}

export {reference} from './reader.mjs';
