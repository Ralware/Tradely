import { validateCandle } from '../components/charts/liveCandleUtils';
import { isDatasetIdentity } from './datasetPolicy';
import { parameterErrors, record, TREND_FALLBACK, validConfig } from './strategyParameters';

function invalid(field: string): never {
  throw new Error('Invalid financial response at ' + field + '. Refresh the data before continuing.');
}

function rows(value: unknown, field: string, check: (row: Record<string, unknown>, label: string) => void) {
  if (!Array.isArray(value)) invalid(field);
  value.forEach((row: unknown, index) => {
    const label = field + '[' + index + ']';
    if (!record(row)) invalid(label);
    check(row, label);
  });
}

function numbers(row: Record<string, unknown>, label: string, keys: string[]) {
  for (const key of keys) if (!Number.isFinite(row[key])) invalid(label + '.' + key);
}

export function validateQuote(row: unknown, label = 'quote') {
  if (!record(row) || typeof row.instrument_id !== 'string' || !row.instrument_id) invalid(label + '.instrument_id');
  if (row.price !== null && !(typeof row.price === 'number' && Number.isFinite(row.price) && row.price > 0))
    invalid(label + '.price');
  if (!row.symbol || !row.market || !row.exchange || !row.currency ||
      row.instrument_id !== [row.market, row.exchange, row.symbol].join(':')) invalid(label + '.identity');
  for (const key of ['retrieved_at', 'quote_time']) {
    const stamp = row[key];
    if (key === 'quote_time' && stamp == null && row.price === null) continue;
    if (typeof stamp !== 'string' || !/(Z|[+-]\d{2}:\d{2})$/.test(stamp) ||
        !Number.isFinite(Date.parse(stamp))) invalid(label + '.' + key);
  }
  for (const key of ['volume', 'previous_close', 'day_high', 'day_low', 'day_change', 'day_change_pct']) {
    const value = row[key];
    if (value != null && (typeof value !== 'number' || !Number.isFinite(value) ||
        (key === 'volume' && value < 0) ||
        (['previous_close', 'day_high', 'day_low'].includes(key) && value <= 0))) invalid(label + '.' + key);
  }
}

function candles(value: unknown) {
  let last = -Infinity;
  rows(value, 'candles', (bar, label) => {
    numbers(bar, label, ['open', 'high', 'low', 'close']);
    if (bar.volume !== null) numbers(bar, label, ['volume']);
    const { candle } = validateCandle(bar);
    if (!candle || candle.time <= last) invalid(label);
    last = candle.time;
  });
}

export function validateFinancialResponse(path: string, value: unknown, method: string) {
  if (!path.startsWith('/api/') || method === 'DELETE') return;
  if (!record(value)) {
    if (path.startsWith('/api/backtests/') || ['/api/market/candles', '/api/backtests/trend-breakout', '/api/portfolio/snapshot',
      '/api/portfolio/transactions', '/api/market/quotes'].includes(path)) invalid('response');
    return;
  }
  if (value.dataset_identity != null && !isDatasetIdentity(value.dataset_identity)) invalid('dataset_identity');
  if (value.instrument != null && (!record(value.instrument) || !value.instrument.instrument_id ||
      typeof value.instrument.symbol !== 'string')) invalid('instrument');
  if (path === '/api/market/candles') candles(value.candles);
  if (record(value.analysis) && value.analysis.candles != null) candles(value.analysis.candles);
  if (path === '/api/market/quotes') rows(value.quotes, 'quotes', validateQuote);
  if (path === '/api/portfolio/snapshot' || path === '/api/portfolio/positions') {
    rows(value.positions, 'positions', (row, label) => {
      numbers(row, label, ['quantity', 'cost_basis']);
      if (row.current_price !== null) numbers(row, label, ['current_price']);
    });
  }
  if (path === '/api/portfolio/transactions' && method === 'GET') {
    rows(value.transactions, 'transactions', (row, label) => numbers(row, label, ['quantity', 'price', 'fees']));
  }
  if (path === '/api/backtests/preflight') {
    if (typeof value.runnable !== 'boolean' || !Number.isSafeInteger(value.local_series_revision)
      || Number(value.local_series_revision) < 0 || !isRequestFingerprint(value.request_fingerprint)
      || !['blocking_issues', 'warnings'].every(field => {
        const items = value[field];
        return Array.isArray(items) && items.every(item => typeof item === 'string');
      })) invalid('history preflight');
    return;
  }
  if (path.startsWith('/api/backtests/experiments/') && path.endsWith('/reproduce')) {
    if (typeof value.matches !== 'boolean' || !Array.isArray(value.differences)
      || value.differences.some(field => typeof field !== 'string')
      || value.matches !== (value.differences.length === 0)) invalid('reproduction');
    return;
  }
  if (path.startsWith('/api/backtests/jobs')) {
    if (path === '/api/backtests/jobs' && method === 'GET') {
      rows(value.jobs, 'research jobs', (job, label) => {
        if (typeof job.id !== 'string' || typeof job.stage !== 'string') invalid(label);
      });
      return;
    }
    if (typeof value.id !== 'string' || typeof value.stage !== 'string') invalid('research job');
    if (value.result != null && !(record(value.result) && (
      value.result.kind === 'study' || value.result.kind === 'research_dataset'
    ))) {
      validateFinancialResponse('/api/backtests/trend-breakout', value.result, method);
    }
    return;
  }
  if (path.endsWith('/trades') && path.startsWith('/api/backtests/experiments/')) {
    numbers(value, 'trade page', ['total']);
    rows(value.trades, 'trades', (row, label) => numbers(row, label, ['quantity', 'entry_price', 'exit_price', 'net_pnl']));
    return;
  }
  if (path.endsWith('/prices') && path.startsWith('/api/backtests/experiments/')) {
    candles(value.candles);
    return;
  }
  if (path.endsWith('/metadata') && path.startsWith('/api/backtests/experiments/')) {
    if (typeof value.id !== 'string' || typeof value.title !== 'string' || typeof value.notes !== 'string') invalid('experiment metadata');
    return;
  }
  if (path === '/api/backtests/trend-breakout' || path.startsWith('/api/backtests/experiments/')) {
    numbers(value, 'backtest', ['initial_capital', 'final_equity', 'net_profit_loss', 'trade_count', 'net_return_pct']);
    if (value.request_fingerprint != null && !isRequestFingerprint(value.request_fingerprint)) invalid('request_fingerprint');
    if (value.local_series_revision != null && (!Number.isSafeInteger(value.local_series_revision)
      || Number(value.local_series_revision) < 0)) invalid('local_series_revision');
    if (Number(value.initial_capital) <= 0 || !Number.isSafeInteger(value.trade_count)
      || Number(value.trade_count) < 0) invalid('backtest capital or trade count');
    if (!validConfig(value.strategy_config) || ((!value.strategy_id || value.strategy_id === TREND_FALLBACK.id) &&
      Object.keys(parameterErrors(value.strategy_config, TREND_FALLBACK)).length))
      invalid('strategy_config');
    rows(value.trades, 'trades', (row, label) => numbers(row, label, ['quantity', 'entry_price', 'exit_price', 'net_pnl']));
    if (!Array.isArray(value.trades) || (value.compact !== true && value.trades.length !== value.trade_count)) invalid('trade_count');
    rows(value.equity_curve, 'equity_curve', (row, label) => {
      numbers(row, label, ['equity']);
      if (row.benchmark_equity != null) numbers(row, label, ['benchmark_equity']);
      if (typeof row.timestamp !== 'string' || !Number.isFinite(Date.parse(row.timestamp))) invalid(label + '.timestamp');
    });
  }
}

function isRequestFingerprint(value: unknown): boolean {
  return typeof value === 'string' && /^v[1-9]\d*:[a-f0-9]{64}$/.test(value);
}
