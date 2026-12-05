import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { performance } from 'node:perf_hooks';
import { startProxy } from '../../../tooling/emukey/research/rpc-delay-proxy.mjs';

function startFakeUpstream() {
  const seen = [];
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8');
      const parsed = JSON.parse(raw);
      seen.push(parsed);

      const handleOne = (item) => ({
        jsonrpc: '2.0',
        id: item.id,
        result: `ok:${item.method}:SECRET_RESULT_VALUE`,
      });

      const payload = Array.isArray(parsed)
        ? parsed.map(handleOne)
        : handleOne(parsed);
      const body = Buffer.from(JSON.stringify(payload), 'utf8');
      res.writeHead(200, {
        'content-type': 'application/json; charset=utf-8',
        'content-length': String(body.length),
      });
      res.end(body);
    });
  });

  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      resolve({
        url: `http://127.0.0.1:${port}`,
        seen,
        close: () =>
          new Promise((done) => {
            server.close(() => done());
            if (typeof server.closeIdleConnections === 'function') {
              server.closeIdleConnections();
            }
          }),
      });
    });
  });
}

test('rpc-delay-proxy forwards single/batch JSON-RPC, enforces delay, exposes admin endpoints, and logs safely', async (t) => {
  const dir = await mkdtemp(join(tmpdir(), 'rpc-delay-proxy-'));
  const logPath = join(dir, 'proxy.ndjson');
  const upstream = await startFakeUpstream();
  const proxy = await startProxy({
    listen: 0,
    upstream: upstream.url,
    log: logPath,
    delayMs: 0,
  });
  const baseUrl = `http://127.0.0.1:${proxy.port}`;

  t.after(async () => {
    await proxy.close();
    await upstream.close();
    await rm(dir, { recursive: true, force: true });
  });

  // 1. Single JSON-RPC request forwarding (d=0)
  const secretParam = '0xdeadbeef_SENSITIVE_SIGNATURE_PARAM';
  const singleRes = await fetch(baseUrl, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      jsonrpc: '2.0',
      id: 1,
      method: 'eth_chainId',
      params: [secretParam],
    }),
  });
  assert.equal(singleRes.status, 200);
  assert.match(singleRes.headers.get('content-type') ?? '', /application\/json/);
  const singleJson = await singleRes.json();
  assert.deepEqual(singleJson, {
    jsonrpc: '2.0',
    id: 1,
    result: 'ok:eth_chainId:SECRET_RESULT_VALUE',
  });

  // 2. Batch JSON-RPC request forwarding (3 items = 1 HTTP request)
  const batchRes = await fetch(baseUrl, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify([
      { jsonrpc: '2.0', id: 10, method: 'eth_blockNumber', params: [secretParam] },
      { jsonrpc: '2.0', id: 11, method: 'eth_getBlockByNumber', params: ['latest', false] },
      { jsonrpc: '2.0', id: 12, method: 'eth_call', params: [{ data: secretParam }] },
    ]),
  });
  assert.equal(batchRes.status, 200);
  const batchJson = await batchRes.json();
  assert.equal(Array.isArray(batchJson), true);
  assert.equal(batchJson.length, 3);
  assert.equal(batchJson[0].id, 10);
  assert.equal(batchJson[2].result, 'ok:eth_call:SECRET_RESULT_VALUE');

  // 3. Delay control via /__delay for d = 0, 25, 100
  for (const d of [0, 25, 100]) {
    const setRes = await fetch(`${baseUrl}/__delay`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ ms: d }),
    });
    assert.equal(setRes.status, 200);
    assert.deepEqual(await setRes.json(), { ms: d });

    const getRes = await fetch(`${baseUrl}/__delay`);
    assert.equal(getRes.status, 200);
    assert.deepEqual(await getRes.json(), { ms: d });

    const t0 = performance.now();
    const rpcRes = await fetch(baseUrl, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: 20 + d,
        method: 'eth_gasPrice',
        params: [secretParam],
      }),
    });
    const elapsed = performance.now() - t0;
    assert.equal(rpcRes.status, 200);
    await rpcRes.json();
    assert.ok(
      elapsed >= d,
      `Expected elapsed (${elapsed.toFixed(2)}ms) >= delay (${d}ms)`,
    );
    assert.ok(
      elapsed < d + 200,
      `Expected elapsed (${elapsed.toFixed(2)}ms) within reasonable tolerance of ${d}ms`,
    );
  }

  // 4. Stats verification via /__stats
  const statsRes = await fetch(`${baseUrl}/__stats`);
  assert.equal(statsRes.status, 200);
  const stats = await statsRes.json();
  assert.equal(stats.requests, 5);
  assert.equal(stats.batches, 1);
  assert.equal(stats.errors, 0);
  assert.ok(stats.addedMs.max >= 100);
  assert.equal(typeof stats.addedMs.p50, 'number');
  assert.equal(typeof stats.addedMs.p95, 'number');
  assert.equal(typeof stats.upstreamMs.p50, 'number');
  assert.equal(typeof stats.upstreamMs.p95, 'number');
  assert.equal(typeof stats.upstreamMs.max, 'number');

  // 5. Reset stats via /__reset-stats
  const resetRes = await fetch(`${baseUrl}/__reset-stats`, { method: 'POST' });
  assert.equal(resetRes.status, 200);
  const afterReset = await (await fetch(`${baseUrl}/__stats`)).json();
  assert.deepEqual(afterReset, {
    requests: 0,
    batches: 0,
    addedMs: { p50: 0, p95: 0, max: 0 },
    upstreamMs: { p50: 0, p95: 0, max: 0 },
    errors: 0,
  });

  // 6. Close proxy to flush NDJSON log, then verify log structure and redaction
  await proxy.close();
  const rawLog = await readFile(logPath, 'utf8');
  assert.ok(!rawLog.includes(secretParam), 'NDJSON log must not contain params');
  assert.ok(
    !rawLog.includes('SECRET_RESULT_VALUE'),
    'NDJSON log must not contain result',
  );

  const lines = rawLog
    .trim()
    .split('\n')
    .map((line) => JSON.parse(line));
  assert.equal(lines.length, 5);
  assert.deepEqual(lines[0].methods, ['eth_chainId']);
  assert.equal(lines[0].batchSize, 1);
  assert.equal(lines[0].status, 200);
  assert.deepEqual(lines[1].methods, [
    'eth_blockNumber',
    'eth_getBlockByNumber',
    'eth_call',
  ]);
  assert.equal(lines[1].batchSize, 3);
  assert.ok(lines[3].addedMs >= 25);
  assert.ok(lines[4].addedMs >= 100);
});
