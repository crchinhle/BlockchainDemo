import http from 'node:http';
import https from 'node:https';
import { createWriteStream } from 'node:fs';
import { mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { performance } from 'node:perf_hooks';

function percentile(sorted, p) {
  if (sorted.length === 0) return 0;
  const idx = Math.ceil((p / 100) * sorted.length) - 1;
  const clamped = Math.max(0, Math.min(sorted.length - 1, idx));
  return Number(sorted[clamped].toFixed(3));
}

function summarize(values) {
  if (values.length === 0) {
    return { p50: 0, p95: 0, max: 0 };
  }
  const sorted = [...values].sort((a, b) => a - b);
  return {
    p50: percentile(sorted, 50),
    p95: percentile(sorted, 95),
    max: Number(sorted[sorted.length - 1].toFixed(3)),
  };
}

function readBody(req) {
  return new Promise((resolveBody, rejectBody) => {
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => resolveBody(Buffer.concat(chunks)));
    req.on('error', rejectBody);
  });
}

function extractRpcMeta(bodyBuffer) {
  try {
    const parsed = JSON.parse(bodyBuffer.toString('utf8'));
    if (Array.isArray(parsed)) {
      return {
        isBatch: true,
        batchSize: parsed.length,
        methods: parsed.map((item) =>
          item && typeof item.method === 'string' ? item.method : 'unknown',
        ),
      };
    }
    if (parsed && typeof parsed === 'object') {
      return {
        isBatch: false,
        batchSize: 1,
        methods: [typeof parsed.method === 'string' ? parsed.method : 'unknown'],
      };
    }
  } catch {
    // Non-JSON or malformed payload; still forward raw body untouched.
  }
  return { isBatch: false, batchSize: 0, methods: [] };
}

async function waitAtLeast(delayMs) {
  const start = performance.now();
  if (delayMs > 0) {
    await new Promise((r) => setTimeout(r, delayMs));
    let remaining = delayMs - (performance.now() - start);
    while (remaining > 0.5) {
      await new Promise((r) => setTimeout(r, Math.ceil(remaining)));
      remaining = delayMs - (performance.now() - start);
    }
    while (performance.now() - start < delayMs) {
      // Sub-0.5ms boundary guard so measured addedMs >= delayMs on Windows timers.
    }
  }
  return performance.now() - start;
}

function forwardHttp(upstreamUrl, method, headers, bodyBuffer) {
  return new Promise((resolveRes, rejectRes) => {
    const mod = upstreamUrl.protocol === 'https:' ? https : http;
    const forwardHeaders = {};
    if (headers['content-type']) {
      forwardHeaders['content-type'] = headers['content-type'];
    }
    if (headers['accept']) {
      forwardHeaders['accept'] = headers['accept'];
    }
    forwardHeaders['content-length'] = String(bodyBuffer.length);

    const req = mod.request(
      {
        protocol: upstreamUrl.protocol,
        hostname: upstreamUrl.hostname,
        port: upstreamUrl.port || (upstreamUrl.protocol === 'https:' ? 443 : 80),
        path: `${upstreamUrl.pathname}${upstreamUrl.search}`,
        method,
        headers: forwardHeaders,
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          resolveRes({
            statusCode: res.statusCode ?? 502,
            contentType: res.headers['content-type'] ?? 'application/json',
            body: Buffer.concat(chunks),
          });
        });
        res.on('error', rejectRes);
      },
    );

    req.on('error', rejectRes);
    req.end(bodyBuffer);
  });
}

function sendJson(res, statusCode, payload) {
  const data = Buffer.from(JSON.stringify(payload), 'utf8');
  res.writeHead(statusCode, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': String(data.length),
  });
  res.end(data);
}

export async function startProxy({
  listen = 58550,
  upstream = 'http://127.0.0.1:58545',
  log = null,
  delayMs = 0,
} = {}) {
  const upstreamUrl = new URL(upstream);
  let currentDelayMs = Number(delayMs);
  if (!Number.isFinite(currentDelayMs) || currentDelayMs < 0) {
    throw new Error('INVALID_DELAY_MS');
  }

  let logStream = null;
  if (log) {
    const logPath = resolve(log);
    await mkdir(dirname(logPath), { recursive: true });
    logStream = createWriteStream(logPath, { flags: 'a', encoding: 'utf8' });
  }

  let requests = 0;
  let batches = 0;
  let errors = 0;
  let addedSamples = [];
  let upstreamSamples = [];

  function stats() {
    return {
      requests,
      batches,
      addedMs: summarize(addedSamples),
      upstreamMs: summarize(upstreamSamples),
      errors,
    };
  }

  function resetStats() {
    requests = 0;
    batches = 0;
    errors = 0;
    addedSamples = [];
    upstreamSamples = [];
  }

  function setDelay(ms) {
    const parsed = Number(ms);
    if (!Number.isFinite(parsed) || parsed < 0) {
      throw new Error('INVALID_DELAY_MS');
    }
    currentDelayMs = parsed;
    return currentDelayMs;
  }

  function writeLog(entry) {
    if (!logStream || logStream.writableEnded) return;
    logStream.write(`${JSON.stringify(entry)}\n`);
  }

  const server = http.createServer(async (req, res) => {
    const urlPath = (req.url ?? '/').split('?')[0];

    try {
      if (urlPath === '/__delay') {
        if (req.method === 'GET') {
          sendJson(res, 200, { ms: currentDelayMs });
          return;
        }
        if (req.method === 'POST') {
          const raw = await readBody(req);
          let body;
          try {
            body = JSON.parse(raw.toString('utf8'));
          } catch {
            sendJson(res, 400, { error: 'INVALID_JSON' });
            return;
          }
          if (
            !body ||
            typeof body.ms !== 'number' ||
            !Number.isFinite(body.ms) ||
            body.ms < 0
          ) {
            sendJson(res, 400, { error: 'INVALID_DELAY_MS' });
            return;
          }
          const updated = setDelay(body.ms);
          sendJson(res, 200, { ms: updated });
          return;
        }
        sendJson(res, 405, { error: 'METHOD_NOT_ALLOWED' });
        return;
      }

      if (urlPath === '/__stats') {
        if (req.method === 'GET') {
          sendJson(res, 200, stats());
          return;
        }
        sendJson(res, 405, { error: 'METHOD_NOT_ALLOWED' });
        return;
      }

      if (urlPath === '/__reset-stats') {
        if (req.method === 'POST') {
          resetStats();
          sendJson(res, 200, stats());
          return;
        }
        sendJson(res, 405, { error: 'METHOD_NOT_ALLOWED' });
        return;
      }

      if (req.method !== 'POST') {
        sendJson(res, 405, { error: 'METHOD_NOT_ALLOWED' });
        return;
      }

      const bodyBuffer = await readBody(req);
      const meta = extractRpcMeta(bodyBuffer);
      requests++;
      if (meta.isBatch) {
        batches++;
      }

      const appliedDelayTarget = currentDelayMs;
      const addedMs = await waitAtLeast(appliedDelayTarget);
      addedSamples.push(addedMs);

      const upstreamStart = performance.now();
      try {
        const upstreamRes = await forwardHttp(
          upstreamUrl,
          'POST',
          req.headers,
          bodyBuffer,
        );
        const upstreamMs = performance.now() - upstreamStart;
        upstreamSamples.push(upstreamMs);

        if (upstreamRes.statusCode >= 500) {
          errors++;
        }

        writeLog({
          at: new Date().toISOString(),
          methods: meta.methods,
          batchSize: meta.batchSize,
          addedMs: Number(addedMs.toFixed(3)),
          upstreamMs: Number(upstreamMs.toFixed(3)),
          status: upstreamRes.statusCode,
        });

        res.writeHead(upstreamRes.statusCode, {
          'content-type': upstreamRes.contentType,
          'content-length': String(upstreamRes.body.length),
        });
        res.end(upstreamRes.body);
      } catch (err) {
        const upstreamMs = performance.now() - upstreamStart;
        upstreamSamples.push(upstreamMs);
        errors++;

        const message = err instanceof Error ? err.message : String(err);
        writeLog({
          at: new Date().toISOString(),
          methods: meta.methods,
          batchSize: meta.batchSize,
          addedMs: Number(addedMs.toFixed(3)),
          upstreamMs: Number(upstreamMs.toFixed(3)),
          status: 502,
          error: message,
        });

        sendJson(res, 502, {
          jsonrpc: '2.0',
          id: null,
          error: { code: -32000, message: 'UPSTREAM_RPC_ERROR' },
        });
      }
    } catch (err) {
      errors++;
      const message = err instanceof Error ? err.message : String(err);
      sendJson(res, 500, { error: message });
    }
  });

  await new Promise((resolveListen, rejectListen) => {
    server.once('error', rejectListen);
    server.listen(Number(listen), '127.0.0.1', () => {
      server.removeListener('error', rejectListen);
      resolveListen();
    });
  });

  const address = server.address();
  const actualPort =
    address && typeof address === 'object' ? address.port : Number(listen);

  let closed = false;
  async function close() {
    if (closed) return;
    closed = true;
    await new Promise((resolveClose) => {
      server.close(() => resolveClose());
      if (typeof server.closeIdleConnections === 'function') {
        server.closeIdleConnections();
      }
    });
    if (logStream && !logStream.writableEnded) {
      await new Promise((resolveFlush, rejectFlush) => {
        logStream.once('finish', resolveFlush);
        logStream.once('error', rejectFlush);
        logStream.end();
      });
    }
  }

  return {
    port: actualPort,
    close,
    setDelay,
    stats,
    resetStats,
  };
}

function parseCliArgs(argv) {
  const opts = {
    listen: 58550,
    upstream: 'http://127.0.0.1:58545',
    log: null,
    delayMs: 0,
  };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--listen') {
      opts.listen = Number(argv[++i]);
    } else if (arg === '--upstream') {
      opts.upstream = argv[++i];
    } else if (arg === '--log') {
      opts.log = argv[++i];
    } else if (arg === '--delay') {
      opts.delayMs = Number(argv[++i]);
    } else {
      throw new Error(`UNKNOWN_ARG:${arg}`);
    }
  }
  return opts;
}

const isMain =
  process.argv[1] &&
  resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url));

if (isMain) {
  const opts = parseCliArgs(process.argv.slice(2));
  const proxy = await startProxy(opts);
  process.stdout.write(`RPC_DELAY_PROXY_READY ${proxy.port}\n`);

  let shuttingDown = false;
  const shutdown = async () => {
    if (shuttingDown) return;
    shuttingDown = true;
    try {
      await proxy.close();
    } finally {
      process.exit(0);
    }
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}
