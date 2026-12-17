import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { sourceInfo, verify } from './sources.mjs';

async function prepare(workdir) {
  await mkdir(workdir, { recursive: true });
  for (const version of ['before', 'after']) {
    const source = sourceInfo(version, workdir);
    let status = 'cached';
    try {
      verify(source, await readFile(source.file));
    } catch (error) {
      // Never overwrite an existing file with unexpected contents.
      if (error.code !== 'ENOENT') throw error;
      const response = await fetch(source.url, {
        signal: AbortSignal.timeout(30_000),
        redirect: 'error',
      });
      if (!response.ok) throw new Error('Upstream HTTP ' + response.status);
      const bytes = new Uint8Array(await response.arrayBuffer());
      verify(source, bytes);
      await writeFile(source.file, bytes, { flag: 'wx' });
      status = 'fetched';
    }
    console.log(JSON.stringify({ version, status, url: source.url, sha256: source.sha256 }));
  }
}

try {
  if (process.argv.length !== 3) throw new Error('Usage: node prepare.mjs <external-cache-dir>');
  await prepare(process.argv[2]);
} catch (error) {
  console.error(error.message);
  process.exitCode = 2;
}
