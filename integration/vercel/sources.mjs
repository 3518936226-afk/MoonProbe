import { createHash } from 'node:crypto';
import { join } from 'node:path';

// The squash merge of vercel/ai#16230 and its only parent. Hash raw bytes,
// including line endings, before decoding or running a downloaded file.
const sources = {
  before: {
    commit: '9f12cd24f51b470037467ad6faf686e4b6a9938b',
    sha256: '89441a3b9265c30225b2141018d6f7a1230b7760c27c27a7b0c0561bacfd376b',
    length: 8911,
  },
  after: {
    commit: '81a284b9aff4b60615e1079b9522649a7593de34',
    sha256: '45e4ef0231361150a343b050b6dd2d4cd33ef7a31d906927886a879732f8cbd7',
    length: 9556,
  },
};

export function sourceInfo(version, workdir) {
  if (version !== 'before' && version !== 'after') {
    throw new Error('Version must be before or after');
  }
  if (!workdir || typeof workdir !== 'string') throw new Error('Missing work directory');
  const source = sources[version];
  return {
    ...source,
    file: join(workdir, version + '.ts'),
    url: 'https://raw.githubusercontent.com/vercel/ai/' + source.commit +
      '/packages/ai/src/util/fix-json.ts',
  };
}

export function verify(source, bytes) {
  const hash = createHash('sha256').update(bytes).digest('hex');
  if (bytes.length !== source.length || hash !== source.sha256) {
    throw new Error('Incorrect fix-json.ts digest for ' + source.commit);
  }
}
