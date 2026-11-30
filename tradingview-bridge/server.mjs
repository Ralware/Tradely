#!/usr/bin/env node
/**
 * Tradely <-> TradingView bridge.
 *
 * Tradely's backend is Python; the unofficial TradingView API used here is an
 * ESM Node.js library. This process exposes the small, read-only surface
 * Tradely needs over HTTP on loopback.
 *
 * Endpoints:
 *   GET /health
 *   GET /candles?symbol=NSE:RELIANCE&timeframe=D&from=...&to=...
 *   GET /quotes?symbols=NSE:RELIANCE,BINANCE:BTCUSDT
 *   GET /symbol?symbol=NSE:RELIANCE
 *   GET /search?q=RELIANCE&limit=20
 *
 * No order execution, no account mutation, no news.
 */

import fs from "node:fs";
import http from "node:http";
import { setMaxListeners } from "node:events";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createLiveQuotes } from "./live-quotes.mjs";
import { BridgeError, createRequestQueue } from "./request-queue.mjs";
import {
  TradingViewClient,
  getCandles,
  getQuote,
  getQuotes,
  getSymbolInfo,
  searchMarkets,
} from "../TradingView-API/TradingView-API-main/dist/index.js";

const require = createRequire(import.meta.url);
const libraryPackage = require("../TradingView-API/TradingView-API-main/package.json");
const MAX_BATCH_SYMBOLS = 100;

// Load optional bridge settings from the repository-root .env. Values already
// present in the process environment win, so shells and service managers can
// override the file without editing it.
function loadEnvFile() {
  const file = path.join(
    path.dirname(fileURLToPath(import.meta.url)),
    "..",
    ".env",
  );
  let text;
  try {
    text = fs.readFileSync(file, "utf8");
  } catch {
    return;
  }
  for (const line of text.replace(/^\uFEFF/, "").split(/\r?\n/)) {
    const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$/);
    if (!match || process.env[match[1]] !== undefined) continue;
    let value = match[2];
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    process.env[match[1]] = value;
  }
}

loadEnvFile();

const HOST = process.env.TRADINGVIEW_BRIDGE_HOST || "127.0.0.1";
if (!["127.0.0.1", "localhost", "::1"].includes(HOST)) {
  throw new Error("TradingView bridge requires a loopback bind address");
}
const PORT = Number(process.env.TRADINGVIEW_BRIDGE_PORT || 8010);
function integerSetting(name, fallback, min, max) {
  const value = Number(process.env[name] ?? fallback);
  if (!Number.isSafeInteger(value) || value < min || value > max) {
    throw new Error(`${name} must be an integer from ${min} to ${max}`);
  }
  return value;
}

const MAX_CONCURRENCY = integerSetting("TRADINGVIEW_BRIDGE_CONCURRENCY", 3, 1, 32);
const withSlot = createRequestQueue({
  concurrency: MAX_CONCURRENCY,
  reservedSlots: 1,
  maxWaiting: integerSetting("TRADINGVIEW_BRIDGE_MAX_WAITING", 48, 0, 512),
  waitMs: integerSetting("TRADINGVIEW_BRIDGE_QUEUE_TIMEOUT_MS", 10_000, 100, 120_000),
});
const CANDLE_TIMEOUT_MS = Math.max(
  5000,
  Number(process.env.TRADINGVIEW_CANDLE_TIMEOUT_MS || 45000),
);
const CANDLE_CACHE_MS = Math.max(
  0,
  Number(process.env.TRADINGVIEW_CANDLE_CACHE_MS || 5000),
);
const QUOTE_TIMEOUT_MS = Math.max(
  5000,
  Number(process.env.TRADINGVIEW_QUOTE_TIMEOUT_MS || 25000),
);
const SYMBOL_TIMEOUT_MS = Math.max(
  5000,
  Number(process.env.TRADINGVIEW_SYMBOL_TIMEOUT_MS || 25000),
);
const SEARCH_TIMEOUT_MS = Math.max(
  5000,
  Number(process.env.TRADINGVIEW_SEARCH_TIMEOUT_MS || 20000),
);

const TIMEFRAME_SECONDS = {
  1: 60,
  3: 180,
  5: 300,
  15: 900,
  30: 1800,
  45: 2700,
  60: 3600,
  120: 7200,
  180: 10800,
  240: 14400,
  360: 21600,
  480: 28800,
  720: 43200,
  D: 86400,
  "3D": 259200,
  W: 604800,
  M: 2592000,
};

const credentials = process.env.TRADINGVIEW_SESSION
  ? {
      session: process.env.TRADINGVIEW_SESSION,
      ...(process.env.TRADINGVIEW_SIGNATURE
        ? { signature: process.env.TRADINGVIEW_SIGNATURE }
        : {}),
    }
  : undefined;

const liveQuotes = createLiveQuotes(() => new TradingViewClient({
  credentials,
  connectTimeoutMs: 10_000,
  inactivityTimeoutMs: 45_000,
}));

function streamQuotes(response, symbols) {
  let ready = false;
  const initial = [];
  function write(payload) {
    if (!response.destroyed && !response.write(JSON.stringify(payload) + "\n")) response.destroy();
  }
  const release = liveQuotes.subscribe(symbols, (payload) => {
    if (ready) write(payload);
    else initial.push(payload);
  });
  if (!release) throw new BridgeError(503, "STREAM_CAPACITY", "TradingView stream is at capacity");
  response.writeHead(200, {
    "content-type": "application/x-ndjson",
    "cache-control": "no-store, no-transform",
  });
  response.once("close", () => { clearInterval(heartbeat); release(); });
  const heartbeat = setInterval(() => write({ heartbeat: true }), 10_000);
  ready = true;
  response.flushHeaders();
  for (const payload of initial) write(payload);
}

const symbolPattern = /^[A-Z0-9][A-Z0-9._:!\-]{0,79}$/;

function parseSymbol(value) {
  const symbol = String(value || "")
    .trim()
    .toUpperCase();
  if (!symbol) {
    throw new BridgeError(400, "INVALID_SYMBOL", "symbol is required");
  }
  if (!symbolPattern.test(symbol)) {
    throw new BridgeError(
      400,
      "INVALID_SYMBOL",
      `invalid symbol ${JSON.stringify(symbol)}`,
    );
  }
  return symbol;
}

function parsePositiveInteger(value, name, fallback, maximum) {
  if (value === null || value === undefined || value === "") return fallback;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 1) {
    throw new BridgeError(
      400,
      "INVALID_ARGUMENT",
      `${name} must be a positive integer`,
    );
  }
  return Math.min(parsed, maximum);
}

function parseUnixSeconds(value, name) {
  if (value === null || value === undefined || value === "") return undefined;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0) {
    throw new BridgeError(
      400,
      "INVALID_ARGUMENT",
      `${name} must be Unix seconds`,
    );
  }
  return parsed;
}

function timeframeSeconds(timeframe) {
  if (Object.hasOwn(TIMEFRAME_SECONDS, timeframe))
    return TIMEFRAME_SECONDS[timeframe];
  if (/^\d+$/.test(timeframe)) return Number(timeframe) * 60;
  return TIMEFRAME_SECONDS.D;
}

function parseSymbols(value) {
  const raw = String(value || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  if (!raw.length) {
    throw new BridgeError(400, "INVALID_SYMBOL", "symbols is required");
  }
  const unique = [...new Set(raw.map(parseSymbol))];
  if (unique.length > MAX_BATCH_SYMBOLS) {
    throw new BridgeError(
      400,
      "INVALID_ARGUMENT",
      `at most ${MAX_BATCH_SYMBOLS} symbols are allowed per request`,
    );
  }
  return unique;
}

// --- Concurrency and short-lived caches -----------------------------------
const caches = new Map();

function cacheKey(...parts) {
  return parts.join("|");
}

function cached(key, ttlMs, loader) {
  const now = Date.now();
  const existing = caches.get(key);
  if (existing && existing.expires > now) return existing.value;
  const value = loader();
  caches.set(key, { value, expires: now + ttlMs });
  if (value && typeof value.then === "function") {
    value.catch(() => {
      if (caches.get(key)?.value === value) caches.delete(key);
    });
  }
  if (caches.size > 512) {
    for (const [entryKey, entry] of caches) {
      if (entry.expires <= now) caches.delete(entryKey);
    }
    while (caches.size > 512) {
      caches.delete(caches.keys().next().value);
    }
  }
  return value;
}

// --- TradingView operations ------------------------------------------------
async function candles(query, signal) {
  const symbol = parseSymbol(query.get("symbol"));
  const timeframe = String(query.get("timeframe") || "D")
    .trim()
    .toUpperCase();
  if (!/^[0-9A-Z]{1,4}$/.test(timeframe)) {
    throw new BridgeError(400, "INVALID_ARGUMENT", "invalid timeframe");
  }
  const adjustment = String(query.get("adjustment") || "splits").toLowerCase();
  if (!["splits", "dividends", "none"].includes(adjustment)) {
    throw new BridgeError(
      400,
      "INVALID_ARGUMENT",
      "adjustment must be splits, dividends or none",
    );
  }

  const from = parseUnixSeconds(query.get("from"), "from");
  const to = parseUnixSeconds(query.get("to"), "to");
  if (from !== undefined && to !== undefined && from > to) {
    throw new BridgeError(400, "INVALID_ARGUMENT", "from must be before to");
  }

  const maxCountParam = query.get("maxCount");
  const requestedMax =
    maxCountParam === null || maxCountParam === ""
      ? undefined
      : parsePositiveInteger(maxCountParam, "maxCount", 20_000, 1_000_000);

  let count;
  let maxCount;
  if (from !== undefined) {
    const end = to ?? Math.floor(Date.now() / 1000);
    const step = timeframeSeconds(timeframe);
    maxCount =
      requestedMax ?? Math.max(1, Math.ceil((end - from) / step) + 3);
  } else {
    // A count request keeps working, but it is no longer capped at one batch.
    count = parsePositiveInteger(query.get("count"), "count", 500, 1_000_000);
    maxCount = requestedMax;
  }

  const key = cacheKey(
    "candles",
    symbol,
    timeframe,
    from ?? "",
    to ?? "",
    count ?? maxCount,
    maxCount ?? "",
    adjustment,
  );
  const loadCandles = (requestSignal) =>
    withSlot(() =>
      withUpstreamRetry(() => getCandles({
        symbol,
        timeframe,
        adjustment,
        ...(from !== undefined ? { from, maxCount } : { count, maxCount }),
        ...(to !== undefined ? { to } : {}),
        timeoutMs: CANDLE_TIMEOUT_MS,
        ...(credentials ? { credentials } : {}),
      }), `candles ${symbol}`, requestSignal),
      { signal: requestSignal },
    );
  const bypassCache = ["1", "true", "yes"].includes(
    String(query.get("bypass_cache") || "").toLowerCase(),
  );
  const result = bypassCache
    ? await loadCandles(signal)
    : await cached(key, CANDLE_CACHE_MS, () => loadCandles());
  const requested = from !== undefined ? maxCount : count;
  return {
    symbol,
    timeframe,
    count: result.length,
    requested_count: requested,
    max_count: maxCount ?? null,
    history_truncated:
      typeof requested === "number" && result.length >= requested,
    from: from ?? null,
    to: to ?? null,
    adjustment,
    is_adjusted: adjustment !== "none",
    source: "TradingView (unofficial)",
    fetched_at: new Date().toISOString(),
    candles: result,
  };
}

async function quotes(symbols, signal) {
  try {
    const data = await withSlot(() =>
      withUpstreamRetry(() => getQuotes({
        symbols,
        timeoutMs: QUOTE_TIMEOUT_MS,
        ...(credentials ? { credentials } : {}),
      }), `quotes batch (${symbols.length})`, signal),
      { urgent: true, signal },
    );
    return {
      quotes: data,
      errors: {},
      requested: symbols.length,
      returned: Object.keys(data).length,
      source: "TradingView (unofficial)",
      fetched_at: new Date().toISOString(),
    };
  } catch (batchError) {
    if (signal.aborted || batchError instanceof BridgeError) throw batchError;
    // getQuotes rejects the whole batch if one symbol fails. Fall back to
    // independent requests so one bad listing cannot blank every quote.
    setMaxListeners(MAX_BATCH_SYMBOLS, signal);
    const settled = await Promise.allSettled(
      symbols.map((symbol) =>
        withSlot(() =>
          withUpstreamRetry(() => getQuote({
            symbol,
            timeoutMs: QUOTE_TIMEOUT_MS,
            ...(credentials ? { credentials } : {}),
          }), `quote ${symbol}`, signal),
          { urgent: true, signal },
        ),
      ),
    );
    const data = {};
    const errors = {};
    settled.forEach((outcome, index) => {
      const symbol = symbols[index];
      if (outcome.status === "fulfilled") data[symbol] = outcome.value;
      else errors[symbol] = errorMessage(outcome.reason);
    });
    if (!Object.keys(data).length) {
      throw new BridgeError(
        502,
        "UPSTREAM_QUOTE_FAILED",
        `TradingView quote request failed for every symbol: ${errorMessage(batchError)}`,
      );
    }
    return {
      quotes: data,
      errors,
      requested: symbols.length,
      returned: Object.keys(data).length,
      source: "TradingView (unofficial)",
      fetched_at: new Date().toISOString(),
    };
  }
}

async function symbolInfo(symbol) {
  const key = cacheKey("symbol", symbol);
  return cached(key, 6 * 60 * 60 * 1000, () =>
    withSlot(() =>
      withUpstreamRetry(() => getSymbolInfo({
        symbol,
        timeoutMs: SYMBOL_TIMEOUT_MS,
        ...(credentials ? { credentials } : {}),
      }), `symbol ${symbol}`),
    ),
  );
}

async function search(query) {
  const value = String(query.get("q") || "").trim();
  if (!value) throw new BridgeError(400, "INVALID_ARGUMENT", "q is required");
  if (value.length > 80)
    throw new BridgeError(400, "INVALID_ARGUMENT", "q is too long");
  const limit = parsePositiveInteger(query.get("limit"), "limit", 20, 50);
  const options = {};
  for (const name of ["type", "exchange", "country", "sector"]) {
    const option = String(query.get(name) || "").trim();
    if (option) options[name] = option;
  }
  const key = cacheKey(
    "search",
    value.toLowerCase(),
    limit,
    JSON.stringify(options),
  );
  const result = await cached(key, 5 * 60 * 1000, () =>
    withSlot(() => withUpstreamRetry(() => searchMarkets(value, options), `search ${value}`)),
  );
  return {
    query: value,
    results: result.slice(0, limit),
    source: "TradingView (unofficial)",
  };
}

// --- HTTP plumbing ---------------------------------------------------------
function errorMessage(error) {
  if (!error) return "unknown error";
  if (typeof error === "string") return error;
  if (error.message) return String(error.message);
  try {
    return JSON.stringify(error);
  } catch {
    return String(error);
  }
}

// Retry only transient TradingView transport/rate-limit failures. Invalid symbols
// and other permanent errors should fail fast rather than being repeated.
async function withUpstreamRetry(operation, label, signal) {
  const maxAttempts = 3;
  for (let attempt = 1; ; attempt += 1) {
    signal?.throwIfAborted();
    try {
      return await operation();
    } catch (error) {
      const message = errorMessage(error);
      const transient = /timeout|timed out|econnreset|econnrefused|enetunreach|eai_again|socket|temporar|\b429\b|\b502\b|\b503\b|\b504\b/i.test(message);
      if (signal?.aborted || !transient || attempt >= maxAttempts) throw error;
      const delayMs = 300 * 2 ** (attempt - 1) + Math.floor(Math.random() * 150);
      console.warn(`[tradely-bridge] ${label.split(" ", 1)[0]} transient failure (attempt ${attempt}/${maxAttempts}); retrying in ${delayMs}ms`);
      await new Promise((resolve) => setTimeout(resolve, delayMs));
    }
  }
}

function sendJson(response, status, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(body),
    "cache-control": "no-store",
  });
  response.end(body);
}

async function route(request, response, signal) {
  const localAuthority = /^(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?$/i;
  if (!localAuthority.test(request.headers.host ?? "")) {
    throw new BridgeError(400, "INVALID_HOST", "Local host required");
  }
  if (request.headers.origin || request.headers["sec-fetch-site"] === "cross-site") {
    throw new BridgeError(403, "INVALID_ORIGIN", "Use the local Tradely API");
  }
  const url = new URL(
    request.url || "/",
    `http://${request.headers.host || "localhost"}`,
  );
  if (request.method !== "GET") {
    throw new BridgeError(405, "METHOD_NOT_ALLOWED", "only GET is supported");
  }

  switch (url.pathname) {
    case "/health":
      return {
        status: "ok",
        service: "tradely-tradingview-bridge",
        provider: "TradingView (unofficial)",
        library: libraryPackage.name,
        version: libraryPackage.version,
        authenticated: Boolean(credentials),
        bind: `${HOST}:${PORT}`,
        queue: withSlot.stats(),
        checked_at: new Date().toISOString(),
      };
    case "/candles":
      return candles(url.searchParams, signal);
    case "/quotes/stream":
      streamQuotes(response, parseSymbols(url.searchParams.get("symbols")));
      return undefined;
    case "/quotes":
      return quotes(parseSymbols(url.searchParams.get("symbols")), signal);
    case "/symbol": {
      const symbol = parseSymbol(url.searchParams.get("symbol"));
      return {
        symbol,
        info: await symbolInfo(symbol),
        source: "TradingView (unofficial)",
      };
    }
    case "/search":
      return search(url.searchParams);
    default:
      throw new BridgeError(
        404,
        "NOT_FOUND",
        `unknown endpoint ${url.pathname}`,
      );
  }
}

const server = http.createServer((request, response) => {
  const started = Date.now();
  const cancellation = new AbortController();
  response.once("close", () => {
    if (!response.writableEnded) cancellation.abort();
  });
  route(request, response, cancellation.signal)
    .then((payload) => {
      if (!response.destroyed && !response.headersSent) sendJson(response, 200, payload);

    })
    .catch((error) => {
      if (response.destroyed) return;
      const status = error instanceof BridgeError ? error.status : 502;
      const code = error instanceof BridgeError ? error.code : "UPSTREAM_ERROR";
      const message = errorMessage(error);
      sendJson(response, status, {
        error: { code, message, details: error?.details ?? null },
        source: "TradingView (unofficial)",
      });
      console.error(`Bridge request failed ${status} ${code} ${Date.now() - started}ms`);
    });
});

server.listen(PORT, HOST, () => {
  console.log(
    `[tradely-bridge] TradingView bridge listening on ${HOST} port ${server.address().port}`,
  );
  console.log(
    `[tradely-bridge] library=${libraryPackage.name}@${libraryPackage.version} ` +
      `authenticated=${Boolean(credentials)} concurrency=${MAX_CONCURRENCY}`,
  );
});

function shutdown(signal) {
  console.log(`[tradely-bridge] ${signal} received; shutting down`);
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 3000).unref();
}

process.on("SIGINT", () => shutdown("SIGINT"));
process.on("SIGTERM", () => shutdown("SIGTERM"));
