import { createHash, randomUUID } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { performance } from 'node:perf_hooks';
import { fileURLToPath, pathToFileURL } from 'node:url';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const backendDir = resolve(repoRoot, 'EmuKey/backend');
const require = createRequire(resolve(backendDir, 'package.json'));

const { privateKeyToAccount, generatePrivateKey } = await import(
  pathToFileURL(require.resolve('viem/accounts')).href
);
const { keccak256, toHex } = await import(
  pathToFileURL(require.resolve('viem')).href
);
const { db, redis, initialize } = await import(
  pathToFileURL(
    resolve(backendDir, 'dist/modules/research/infrastructure.js'),
  ).href
);
const { ChainV2, deviceIdentity, centralIssue, centralMutate } = await import(
  pathToFileURL(resolve(backendDir, 'dist/modules/research/protocol-v2.js'))
    .href
);
const { uuidToBytes16 } = await import(
  pathToFileURL(
    resolve(backendDir, 'dist/platform/crypto/license-crypto.js'),
  ).href
);

const OPERATIONS = [
  'issue',
  'activate',
  'deactivate',
  'renew',
  'transfer',
  'revoke',
];
const SOURCES = ['chain', 'postgresql'];

function parseArgs(argv) {
  let outDir = null;
  let repetitions = 30;
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--repetitions') {
      const parsed = Number(argv[++i]);
      if (!Number.isInteger(parsed) || parsed < 1) {
        throw new Error('INVALID_REPETITIONS');
      }
      repetitions = parsed;
    } else if (!arg.startsWith('--') && !outDir) {
      outDir = arg;
    } else {
      throw new Error(`UNKNOWN_ARG:${arg}`);
    }
  }
  if (!outDir) {
    throw new Error(
      'USAGE: node tooling/emukey/research/e04b-write-cost.mjs <outDir> [--repetitions 30]',
    );
  }
  return { outDir: resolve(process.cwd(), outDir), repetitions };
}

function sha256(input) {
  return createHash('sha256').update(input).digest('hex');
}

function csvCell(value) {
  if (value === null || value === undefined) return '';
  const str = String(value);
  if (str.includes(',') || str.includes('"') || str.includes('\n')) {
    return `"${str.replaceAll('"', '""')}"`;
  }
  return str;
}

function median(sorted) {
  if (sorted.length === 0) return '';
  const mid = Math.floor(sorted.length / 2);
  if (sorted.length % 2 === 1) {
    return sorted[mid];
  }
  return (sorted[mid - 1] + sorted[mid]) / 2;
}

function percentile(sorted, p) {
  if (sorted.length === 0) return '';
  const idx = Math.ceil((p / 100) * sorted.length) - 1;
  return sorted[Math.max(0, Math.min(sorted.length - 1, idx))];
}

function formatNum(val, decimals = 3) {
  if (val === '' || val === null || val === undefined) return '';
  return Number(val.toFixed(decimals));
}

async function rpcCall(rpcUrl, method, params = []) {
  const res = await fetch(rpcUrl, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
  });
  if (!res.ok) {
    throw new Error(`RPC_HTTP_${res.status}:${method}`);
  }
  const body = await res.json();
  if (body.error) {
    throw new Error(`RPC_ERROR:${method}:${body.error.message ?? 'unknown'}`);
  }
  return body.result;
}

function randomReqHex() {
  return keccak256(toHex(randomUUID()));
}

const { outDir, repetitions } = parseArgs(process.argv.slice(2));
const rpcUrl = process.env.RESEARCH_RPC_URL ?? 'http://127.0.0.1:58545';
const startedAt = new Date().toISOString();
const rows = [];
const errors = [];
let chainId = null;
let instanceId = null;

await mkdir(resolve(outDir, 'raw'), { recursive: true });
await mkdir(resolve(outDir, 'analysis'), { recursive: true });

try {
  chainId = await rpcCall(rpcUrl, 'eth_chainId');
  if (chainId !== '0x7a69') {
    throw new Error(`WRONG_CHAIN_ID:${chainId}`);
  }
  const metadata = await rpcCall(rpcUrl, 'hardhat_metadata');
  instanceId = metadata?.instanceId ?? null;

  await initialize();
  const chain = new ChainV2();
  const originalCwd = process.cwd();
  try {
    process.chdir(backendDir);
    await chain.init(false);
  } finally {
    process.chdir(originalCwd);
  }

  const accounts = await chain.wallet.getAddresses();
  const issuer = accounts[0];
  const owner = accounts[1];
  const nextOwner = accounts[2];
  if (!issuer || !owner || !nextOwner) {
    throw new Error('LOCAL_ACTORS_REQUIRED');
  }

  const product = randomUUID();
  const productBytes16 = uuidToBytes16(product);
  await chain.send(issuer, 'registerProduct', [productBytes16, issuer]);
  await db.query('INSERT INTO research.v2_products(id,issuer) VALUES($1,$2)', [
    product,
    issuer,
  ]);

  async function measureChainOp(repetition, licenseHash, operation, actor, args) {
    const t0 = performance.now();
    try {
      const receipt = await chain.send(actor, operation, args);
      const latencyMs = Number((performance.now() - t0).toFixed(3));
      const row = {
        at: new Date().toISOString(),
        source: 'chain',
        operation,
        repetition,
        license_id_hash: licenseHash,
        gas_used: receipt.gasUsed.toString(),
        effective_gas_price:
          receipt.effectiveGasPrice != null
            ? receipt.effectiveGasPrice.toString()
            : '',
        latency_ms: latencyMs,
        status: receipt.status,
        block_number: receipt.blockNumber.toString(),
      };
      rows.push(row);
      if (receipt.status !== 'success') {
        errors.push({
          source: 'chain',
          operation,
          repetition,
          error: `TX_STATUS_${receipt.status}`,
        });
      }
      return true;
    } catch (err) {
      const latencyMs = Number((performance.now() - t0).toFixed(3));
      const message = err instanceof Error ? err.message : String(err);
      rows.push({
        at: new Date().toISOString(),
        source: 'chain',
        operation,
        repetition,
        license_id_hash: licenseHash,
        gas_used: '',
        effective_gas_price: '',
        latency_ms: latencyMs,
        status: 'error',
        block_number: '',
        error: message,
      });
      errors.push({ source: 'chain', operation, repetition, error: message });
      return false;
    }
  }

  async function measurePgOp(repetition, licenseHash, operation, fn) {
    const t0 = performance.now();
    try {
      await fn();
      const latencyMs = Number((performance.now() - t0).toFixed(3));
      rows.push({
        at: new Date().toISOString(),
        source: 'postgresql',
        operation,
        repetition,
        license_id_hash: licenseHash,
        gas_used: '',
        effective_gas_price: '',
        latency_ms: latencyMs,
        status: 'success',
        block_number: '',
      });
      return true;
    } catch (err) {
      const latencyMs = Number((performance.now() - t0).toFixed(3));
      const message = err instanceof Error ? err.message : String(err);
      rows.push({
        at: new Date().toISOString(),
        source: 'postgresql',
        operation,
        repetition,
        license_id_hash: licenseHash,
        gas_used: '',
        effective_gas_price: '',
        latency_ms: latencyMs,
        status: 'error',
        block_number: '',
        error: message,
      });
      errors.push({
        source: 'postgresql',
        operation,
        repetition,
        error: message,
      });
      return false;
    }
  }

  for (let rep = 1; rep <= repetitions; rep++) {
    // 1) Chain lifecycle on a fresh license
    const chainLicense = randomUUID();
    const chainLicenseHash = sha256(chainLicense);
    const chainLicenseId = uuidToBytes16(chainLicense);
    const chainDeviceAddr = privateKeyToAccount(generatePrivateKey()).address;
    const chainDevice = deviceIdentity(chainLicense, chainDeviceAddr);
    const latestBlock = await chain.rpc.getBlock();
    const baseExpirySec = BigInt(
      Math.max(Math.floor(Date.now() / 1000), Number(latestBlock.timestamp)) +
        3600,
    );

    await measureChainOp(rep, chainLicenseHash, 'issue', issuer, [
      chainLicenseId,
      productBytes16,
      owner,
      baseExpirySec,
      3,
      true,
    ]);
    await measureChainOp(rep, chainLicenseHash, 'activate', owner, [
      chainLicenseId,
      chainDevice,
      1n,
      randomReqHex(),
    ]);
    await measureChainOp(rep, chainLicenseHash, 'deactivate', owner, [
      chainLicenseId,
      chainDevice,
    ]);
    await measureChainOp(rep, chainLicenseHash, 'renew', issuer, [
      chainLicenseId,
      baseExpirySec + 600n,
    ]);
    await measureChainOp(rep, chainLicenseHash, 'transfer', owner, [
      chainLicenseId,
      nextOwner,
    ]);
    await measureChainOp(rep, chainLicenseHash, 'revoke', issuer, [
      chainLicenseId,
    ]);

    // 2) PostgreSQL authority lifecycle on a fresh license
    const pgLicense = randomUUID();
    const pgLicenseHash = sha256(pgLicense);
    const pgDeviceAddr = privateKeyToAccount(generatePrivateKey()).address;
    const pgDevice = deviceIdentity(pgLicense, pgDeviceAddr);
    const pgExpiryMs = Date.now() + 3600_000;

    await measurePgOp(rep, pgLicenseHash, 'issue', () =>
      centralIssue(pgLicense, product, issuer, owner, pgExpiryMs, 3, true),
    );
    await measurePgOp(rep, pgLicenseHash, 'activate', () =>
      centralMutate(pgLicense, owner, 'activate', pgDevice, randomUUID(), 1),
    );
    await measurePgOp(rep, pgLicenseHash, 'deactivate', () =>
      centralMutate(pgLicense, owner, 'deactivate', pgDevice),
    );
    await measurePgOp(rep, pgLicenseHash, 'renew', () =>
      centralMutate(pgLicense, issuer, 'renew', pgExpiryMs + 600_000),
    );
    await measurePgOp(rep, pgLicenseHash, 'transfer', () =>
      centralMutate(pgLicense, owner, 'transfer', nextOwner),
    );
    await measurePgOp(rep, pgLicenseHash, 'revoke', () =>
      centralMutate(pgLicense, issuer, 'revoke', ''),
    );
  }
} catch (err) {
  const message = err instanceof Error ? err.message : String(err);
  errors.push({ source: 'harness', operation: 'setup', repetition: 0, error: message });
} finally {
  try {
    await db.end();
  } catch {
    // ignore cleanup errors
  }
  try {
    redis.disconnect();
  } catch {
    // ignore cleanup errors
  }
}

const endedAt = new Date().toISOString();
const expectedRows = SOURCES.length * OPERATIONS.length * repetitions;
const succeededRows = rows.filter((r) => r.status === 'success').length;
const state =
  errors.length === 0 && succeededRows === expectedRows
    ? 'COMPLETED'
    : 'FAILED';

const ndjsonContent =
  rows.map((r) => JSON.stringify(r)).join('\n') + (rows.length ? '\n' : '');
await writeFile(resolve(outDir, 'raw/e04b.ndjson'), ndjsonContent, 'utf8');

const costHeader =
  'source,operation,repetition,license_id_hash,gas_used,effective_gas_price,latency_ms,status,block_number';
const costLines = rows.map((r) =>
  [
    r.source,
    r.operation,
    r.repetition,
    r.license_id_hash,
    r.gas_used,
    r.effective_gas_price,
    r.latency_ms,
    r.status,
    r.block_number,
  ]
    .map(csvCell)
    .join(','),
);
await writeFile(
  resolve(outDir, 'analysis/e04b-write-cost.csv'),
  [costHeader, ...costLines].join('\n') + '\n',
  'utf8',
);

const summaryHeader =
  'source,operation,n,median_latency_ms,p95_latency_ms,min_latency_ms,max_latency_ms,median_gas_used';
const summaryLines = [];
for (const source of SOURCES) {
  for (const operation of OPERATIONS) {
    const subset = rows.filter(
      (r) =>
        r.source === source &&
        r.operation === operation &&
        r.status === 'success',
    );
    const latencies = subset
      .map((r) => r.latency_ms)
      .sort((a, b) => a - b);
    const gases =
      source === 'chain'
        ? subset
            .map((r) => Number(r.gas_used))
            .filter((g) => Number.isFinite(g))
            .sort((a, b) => a - b)
        : [];
    summaryLines.push(
      [
        source,
        operation,
        subset.length,
        formatNum(median(latencies)),
        formatNum(percentile(latencies, 95)),
        latencies.length ? formatNum(latencies[0]) : '',
        latencies.length ? formatNum(latencies[latencies.length - 1]) : '',
        gases.length ? formatNum(median(gases), 0) : '',
      ]
        .map(csvCell)
        .join(','),
    );
  }
}
await writeFile(
  resolve(outDir, 'analysis/e04b-write-summary.csv'),
  [summaryHeader, ...summaryLines].join('\n') + '\n',
  'utf8',
);

const resultPayload = {
  state,
  repetitions,
  expectedOperations: expectedRows,
  recordedOperations: rows.length,
  succeededOperations: succeededRows,
  sequence:
    'Fresh license per repetition per source; sequential lifecycle issue -> activate -> deactivate -> renew -> transfer -> revoke on that license; no license reuse across repetitions.',
  boundary: {
    chain:
      'performance.now() around ChainV2.send() (eth_chainId check + wallet.writeContract submission + waitForTransactionReceipt on local Hardhat 31337 automine).',
    postgresql:
      'performance.now() around protocol-v2 authority calls: centralIssue() (SELECT product + INSERT license) and centralMutate() (pool.connect + BEGIN -> FOR UPDATE -> mutation -> COMMIT + release).',
  },
  instanceId,
  chainId,
  startedAt,
  endedAt,
  errors,
};
await writeFile(
  resolve(outDir, 'result.json'),
  JSON.stringify(resultPayload, null, 2) + '\n',
  'utf8',
);

const artifactFiles = [
  'raw/e04b.ndjson',
  'analysis/e04b-write-cost.csv',
  'analysis/e04b-write-summary.csv',
  'result.json',
];
const checksums = {};
for (const rel of artifactFiles) {
  checksums[rel] = sha256(await readFile(resolve(outDir, rel)));
}
await writeFile(
  resolve(outDir, 'checksums.json'),
  JSON.stringify(checksums, null, 2) + '\n',
  'utf8',
);

process.stdout.write(
  `E04B_${state} rows=${rows.length} succeeded=${succeededRows}/${expectedRows} out=${outDir}\n`,
);
process.exit(state === 'COMPLETED' ? 0 : 1);
