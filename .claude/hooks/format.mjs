// PostToolUse 훅: Claude가 방금 수정한 파일 하나만 포매터로 정리합니다.
// 포매터가 아직 설치되지 않았으면 조용히 넘어갑니다. Markdown은 표가 깨지지 않게 건드리지 않습니다.
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { extname, join } from 'node:path';

const isWin = process.platform === 'win32';
const root = process.env.CLAUDE_PROJECT_DIR ?? process.cwd();

let input = {};
try {
  input = JSON.parse(readFileSync(0, 'utf8') || '{}');
} catch {
  process.exit(0);
}
const file = input.tool_input?.file_path;
if (!file || !existsSync(file)) process.exit(0);

const run = (cmd, args) =>
  spawnSync(isWin ? `"${cmd}"` : cmd, args.map((a) => (isWin ? `"${a}"` : a)), {
    cwd: root,
    stdio: 'ignore',
    shell: isWin,
  });

const ext = extname(file).toLowerCase();

if (['.ts', '.tsx', '.js', '.jsx', '.mjs', '.json', '.css'].includes(ext)) {
  const prettier = join(root, 'node_modules', '.bin', isWin ? 'prettier.cmd' : 'prettier');
  if (existsSync(prettier)) run(prettier, ['--write', file]);
} else if (ext === '.py') {
  const venvRuff = join(root, 'apps', 'worker', '.venv', isWin ? 'Scripts' : 'bin', isWin ? 'ruff.exe' : 'ruff');
  run(existsSync(venvRuff) ? venvRuff : 'ruff', ['format', file]);
}

process.exit(0);
