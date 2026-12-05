import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';

const script = resolve('tooling/emukey/research/Run-Review7.ps1');
const initial = 'PHASE: READY\r\nUPDATED: old\r\nFORMAL_PID: none\r\nINSTANCE: 0x123\r\nFORMAL_PROGRESS: waiting\r\n\r\n## Sự cố\r\n- old incident\r\n\r\n## Preserve\r\nVietnamese: dữ liệu\r\n';
async function run(extra = [], content = initial) {
  const dir = await mkdtemp(join(tmpdir(), 'review7-orchestrator-'));
  const state = join(dir, 'state.md');
  const evidence = join(dir, 'evidence');
  await writeFile(state, content);
  const child = spawnSync('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script, '-DryRun', '-StateFile', state, '-Evidence', evidence, ...extra], { encoding: 'utf8' });
  assert.equal(child.status, 0, `${child.stdout}\n${child.stderr}`);
  const files = await readdir(evidence);
  const log = await readFile(join(evidence, files.find(x => /^run-review7-.*\.log$/.test(x))), 'utf8');
  return { dir, state: await readFile(state, 'utf8'), log };
}

test('dry run orders phases, analysis, packaging and preserves state', async () => {
  const result = await run();
  try {
    const commands = result.log.split(/\r?\n/).filter(x => x.includes(' COMMAND ')).map(x => x.slice(x.indexOf('COMMAND ') + 8));
    const phases = ['e12', 'e13', 'e16', 'e14', 'e13b'];
    const campaigns = ['e12-central-2x3', 'e13-token-lifetime', 'e16-license-count', 'e14-concurrency', 'e13-token-lifetime'];
    assert.equal(commands.length, 11);
    for (let i = 0; i < phases.length; i++) {
      assert.match(commands[i * 2], new RegExp(`^node tooling/emukey/research/review7-run\\.mjs .* ${phases[i]}$`));
      assert.match(commands[i * 2 + 1], new RegExp(`^python tooling/emukey/research/analyze-review7\\.py ${phases[i]} .*${campaigns[i]}$`));
    }
    assert.match(commands.at(-1), /^python tooling\/emukey\/research\/package-review7\.py --evidence /);
    assert.match(result.state, /^PHASE: R7_PACKAGED$/m);
    assert.match(result.state, /^FORMAL_PID: none$/m);
    assert.match(result.state, /## Sự cố\r?\n- .*: E14_PRE_PROCESSES DRYRUN/);
    assert.ok(result.state.includes('- old incident\r\n\r\n## Preserve\r\nVietnamese: dữ liệu\r\n'));
  } finally { await rm(result.dir, { recursive: true, force: true }); }
});

test('state insertion and incident preserve unrelated content', async () => {
  const result = await run([], initial.replace('FORMAL_PROGRESS: waiting\r\n', ''));
  try {
    assert.match(result.state, /^FORMAL_PROGRESS: e13b done ok\r?$/m);
    assert.match(result.state, /^INSTANCE: 0x123\r?$/m);
    assert.ok(result.state.endsWith('## Preserve\r\nVietnamese: dữ liệu\r\n'));
    assert.equal((result.state.match(/- old incident/g) || []).length, 1);
  } finally { await rm(result.dir, { recursive: true, force: true }); }
});
