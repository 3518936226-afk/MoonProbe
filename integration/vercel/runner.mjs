import { readFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
import { runInNewContext } from 'node:vm';
import { sourceInfo, verify } from './sources.mjs';

function loadFixJson(version, workdir) {
  const source = sourceInfo(version, workdir);
  const bytes = readFileSync(source.file);
  verify(source, bytes);

  // Only these two reviewed pure functions are trusted. The VM keeps their
  // namespace separate. The digest pin, not the VM, establishes source identity.
  const js = stripTypeScriptTypes(bytes.toString('utf8'));
  if (!/^export function fixJson\(/m.test(js)) throw new Error('Unexpected export');
  const script = js.replace(/^export function fixJson\(/m, 'function fixJson(');
  return runInNewContext(script + '\nfixJson', Object.create(null), {
    filename: version + '.ts',
    contextCodeGeneration: { strings: false, wasm: false },
  });
}

function checkInput(bytes, cuts) {
  if (!(bytes instanceof Uint8Array) || !Array.isArray(cuts)) {
    throw new TypeError('Expected Uint8Array and an array of byte offsets');
  }
  let previous = 0;
  for (const cut of cuts) {
    if (!Number.isSafeInteger(cut) || cut <= previous || cut >= bytes.length) {
      throw new RangeError('Cuts must increase strictly within the input');
    }
    previous = cut;
  }
  // Invalid full documents must never count as a failing repair.
  try {
    JSON.parse(new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes));
  } catch {
    throw new Error('Expected a complete UTF-8 JSON document');
  }
}

export function makeRunner(version, workdir) {
  const fixJson = loadFixJson(version, workdir);
  return (bytes, cuts) => {
    checkInput(bytes, cuts);
    const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
    let prefix = '';
    let start = 0;
    let firstFailure;
    for (const end of [...cuts, bytes.length]) {
      const partial = end !== bytes.length;
      prefix += decoder.decode(bytes.subarray(start, end), { stream: partial });
      start = end;
      const preview = fixJson(prefix);
      try {
        JSON.parse(preview);
      } catch (error) {
        if (!(error instanceof SyntaxError)) throw error;
        if (!partial) throw new Error('Repair failed on the complete document');
        firstFailure ??= end;
      }
    }
    if (firstFailure !== undefined) {
      return { code: 'INVALID_PREVIEW', detail: 'Invalid repaired JSON at byte ' + firstFailure };
    }
    return {
      code: 'OK',
      detail: cuts.length === 0 ? 'Parsed complete document' :
        'Parsed all ' + (cuts.length + 1) + ' repaired prefixes',
    };
  };
}

if (import.meta.main) {
  try {
    if (process.argv.length !== 6) {
      throw new Error('Usage: node runner.mjs <before|after> <cache-dir> <base64> <cuts|->');
    }
    const [, , version, workdir, base64, split] = process.argv;
    const bytes = Buffer.from(base64, 'base64');
    if (bytes.toString('base64') !== base64) throw new Error('Expected canonical Base64');
    if (split !== '-' && !/^[1-9]\d*(,[1-9]\d*)*$/.test(split)) {
      throw new Error('Expected comma-separated positive byte offsets or -');
    }
    const cuts = split === '-' ? [] : split.split(',').map(Number);
    console.log(JSON.stringify(makeRunner(version, workdir)(bytes, cuts)));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 2;
  }
}
