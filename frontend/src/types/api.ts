import type { DatasetIdentity } from '../services/datasetPolicy';
export type Market = 'india' | 'global' | 'crypto';
export type AdjustmentStatus = 'adjusted' | 'unadjusted' | 'unknown';

export type TransactionIntent = 'BUY' | 'SELL' | 'SELL_SHORT' | 'BUY_TO_COVER';
export type Side = 'BUY' | 'SELL';
export type DirectionMode = 'long_only' | 'short_only' | 'long_short';
export type BacktestInterval = '1h' | '2h' | '4h' | '1d' | '1wk';
export type BacktestDataQualityPolicy = 'strict_verified' | 'exploratory_unverified';
export type PositionDirection = 'LONG' | 'SHORT';

export type AssetType = 'equity' | 'crypto';

export type QuoteFreshness =
  | 'live'
  | 'delayed'
  | 'eod'
  | 'historical'
  | 'cached'
  | 'stale'
  | 'unavailable';

export type QuoteType =
  | 'execution'
  | 'real_time'
  | 'delayed'
  | 'last_available'
  | 'previous_close'
  | 'end_of_day'
  | 'historical'
  | 'cached'
  | 'stale'
  | 'unavailable';

export interface TradingQuantityRules {
  quantity_step: number | null;
  min_quantity: number | null;
  fractional: boolean | null;
  min_notional: number | null;
  source: string | null;
}

export interface InstrumentCapabilities {
  instrument_id: string;
  status: string;
  quote_available: boolean;
  real_time_streaming: boolean;
  historical_ohlcv: boolean;
  supported_intervals: string[];
  adjusted_history: boolean;
  technicals: boolean;
  backtesting_eligible: boolean;
  corporate_events: boolean;
  news: boolean;
  provider: string;
  provider_key: string;
  quote_freshness: string;
  quantity: TradingQuantityRules;
  data_limitations: string[];
}

export interface Instrument {
  instrument_id: string;
  symbol: string;
  name: string;
  market: Market;
  exchange: string;
  currency: string;
  asset_type: AssetType;
  provider: string;
  provider_symbol: string;
  display_name?: string | null;
  base_currency?: string | null;
  quote_currency?: string | null;
  settlement_currency?: string | null;
  trading_pair?: string | null;
  provider_instrument_id?: string | null;
  supported_intervals?: string[];
  status?: string;
  catalogue_source?: string | null;
  catalogue_updated_at?: string | null;
  is_catalogue?: boolean;
  aliases?: string[];
  capabilities?: InstrumentCapabilities;
  asset_label?: string;
  price_scale?: number | null;
  price_precision?: number | null;
  min_move?: number | null;
  price_currency?: string | null;
}

export interface PriceMetadata {
  price_scale?: number | null;
  price_precision?: number | null;
  min_move?: number | null;
  price_currency?: string | null;
}

export type InstrumentRecognitionStatus = 'resolved' | 'ambiguous' | 'not_found' | 'unsupported';

export type InstrumentMatchType =
  | 'instrument_id'
  | 'symbol'
  | 'provider_symbol'
  | 'alias'
  | 'name'
  | 'partial_symbol'
  | 'partial_name';

export interface InstrumentCandidate {
  instrument_id: string;
  symbol: string;
  name: string;
  display_name?: string | null;
  market: Market;
  exchange: string;
  currency: string;
  asset_type: AssetType;
  provider: string;
  provider_symbol: string;
  base_currency?: string | null;
  quote_currency?: string | null;
  trading_pair?: string | null;
  status?: string;
  score?: number;
  match_type?: InstrumentMatchType;
  asset_label?: string;
}

export interface RecognizedAsset {
  symbol: string;
  asset_class: string;
  base_currency: string;
  quote_currency: string;
  trading_pair: string;
  reason: string;
}

export interface Quote {
  price_decimal?: string;
  valuation_eligible?: boolean;
  valuation_expires_at?: string | null;
  transaction_eligible?: boolean;
  transaction_expires_at?: string | null;
  price_type?: 'last';
  instrument_id: string;
  symbol: string;
  name?: string;
  market: Market;
  exchange: string;
  currency: string;
  asset_type?: AssetType;
  provider: string;
  provider_symbol?: string;
  price: number | null;
  previous_close: number | null;
  day_change: number | null;
  day_change_pct: number | null;
  day_high: number | null;
  day_low: number | null;
  high_52_week?: number | null;
  low_52_week?: number | null;
  volume: number | null;
  quote_time: string | null;
  retrieved_at: string;
  quote_type: QuoteType;
  freshness: QuoteFreshness;
  is_stale: boolean;
  age_seconds: number | null;
  market_status: string;
  delay_seconds?: number | null;
  delay_status?: 'verified' | 'streaming' | 'exchange_timestamp' | 'unknown' | string;
  update_mode?: string | null;
  provider_session?: string | null;
  is_tradable?: boolean | null;
  observation_timestamp_source?: string | null;
  provider_exchange?: string | null;
  transport?: string;
  is_adjusted?: boolean | null;
  adjustment_status?: AdjustmentStatus;
  provider_freshness?: string | null;
  error: string | null;
}

export interface Candle {
  timestamp: string;
  expected_close_at?: string;
  observed_at?: string;
  provider_observation_at?: string | null;
  freshness?: string;
  open: number;
  high: number;
  low: number;
  close: number;
  /** `null` means the provider did not report volume; it is unknown, not zero. */
  volume: number | null;
}

export type OpenPeriodName = 'daily' | 'weekly' | 'monthly';

export interface OpenPeriod {
  period: OpenPeriodName;
  period_start: string | null;
  period_end: string | null;
  open: number | null;
  low: number | null;
  high: number | null;
  current_price: number | null;
  current_price_timestamp: string | null;
  authoritative_at?: string | null;
  low_timestamp?: string | null;
  high_timestamp?: string | null;
  action_basis_revision: number;
  open_timestamp: string | null;
  provider: string;
  provider_symbol: string;
  currency: string;
  session_policy: string;
  adjustment_mode: string;
  is_forming: boolean;
  outside_range: boolean;
  freshness_status: string;
  coverage_status: string;
  data_revision: number;
}

export interface OpenComparison {
  instrument_id: string;
  provider: string;
  currency: string;
  market_status: string;
  as_of: string;
  exchange_timezone: string;
  session_open: string | null;
  session_close: string | null;
  periods: Record<OpenPeriodName, OpenPeriod>;
}

export interface CandlesResponse {
  verified_breaks?: { opened: number; closed: number; next: number; slots: number }[];
  spot_status?: string | null;
  delta_from?: number | null;
  verified_available?: { first: string; last: string; count: number };
  coverage_quality?: Record<string, number>;
  publication_delay_seconds?: number;
  price_basis_status?: string;
  requested_coverage?: [number, number];
  server_time?: string;
  dataset_identity?: DatasetIdentity;
  symbol: string;
  market: Market;
  exchange: string | null;
  interval: string;
  instrument?: Instrument | null;
  price_metadata?: PriceMetadata | null;
  source: string;
  is_adjusted: boolean | null;
  adjustment_status?: AdjustmentStatus;
  freshness: string;
  is_stale: boolean;
  history_truncated: boolean;
  history_pages: number | null;
  data_revision?: number;
  last_candle_confirmed?: boolean | null;
  forming_bar_excluded?: boolean;
  forming_candle?: Candle | null;
  last_candle_at: string;
  count: number;
  candles: Candle[];
  warnings: string[];
}

export type IndicatorValues = Record<string, number | null>;

export interface LatestOhlcv {
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface AnalysisResponse {
  symbol: string;
  market: Market;
  exchange: string | null;
  interval: string;
  instrument?: Instrument | null;
  price_metadata?: PriceMetadata | null;
  source: string;
  is_adjusted: boolean | null;
  adjustment_status?: AdjustmentStatus;
  is_stale: boolean;
  history_truncated: boolean;
  history_pages: number | null;
  last_candle_confirmed?: boolean | null;
  forming_bar_excluded?: boolean;
  as_of: string;
  fingerprint: string;
  latest: LatestOhlcv;
  indicators: IndicatorValues;
  warnings: string[];
  candles: Candle[];
}

export interface IndicatorSeriesRow {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  [indicator: string]: number | string | null;
}

export interface IndicatorSeriesResponse {
  symbol: string;
  market: Market;
  exchange: string | null;
  interval: string;
  instrument?: Instrument | null;
  price_metadata?: PriceMetadata | null;
  source: string;
  is_adjusted: boolean | null;
  adjustment_status?: AdjustmentStatus;
  is_stale: boolean;
  as_of: string;
  fingerprint: string;
  count: number;
  series: IndicatorSeriesRow[];
}

export interface WatchlistItem {
  id: number;
  symbol: string;
  market: Market;
  exchange: string;
  display_name: string;
  created_at: string;
  instrument_id?: string;
  currency?: string;
  asset_type?: AssetType;
  provider?: string;
  provider_symbol?: string;
  name?: string;
  is_held?: boolean;
  held_quantity?: number;
}

export interface WatchlistResponse {
  items: WatchlistItem[];
}

export interface AddWatchlistRequest {
  instrument_id?: string | null;
  symbol?: string;
  market?: Market;
  exchange?: string | null;
  display_name?: string | null;
}

export interface VenueRules extends TradingRules {
  instrument_id: string;
  price_tick: number;
  short_allowed: boolean;
}

export interface BacktestRequest {
  execution_mode?: 'normalized' | 'venue';
  venue_rules?: VenueRules;
  instrument_id?: string;
  symbol?: string;
  market?: Market;
  exchange?: string | null;
  interval?: BacktestInterval;
  days?: number;
  evaluation_start?: string;
  evaluation_end?: string;
  history_mode?: 'configured' | 'available';
  strategy_id?: string;
  variant?: 'A' | 'B' | 'C';
  provider?: string;
  data_quality_policy?: BacktestDataQualityPolicy;
  initial_capital?: number;
  risk_fraction?: number;
  cost_bps_per_side?: number;
  commission_bps_per_side?: number;
  slippage_bps_per_side?: number;
  max_position_fraction?: number;
  direction_mode?: DirectionMode;
  strategy_config?: BacktestParameters;
}

export type BacktestParameters = Record<string, number | boolean | string | undefined>;

export interface BacktestTrade {
  net_return_pct?: number;
  signal_close?: string;
  signal_available_at?: string;
  entry_observation?: string;
  exit_observation?: string;
  initial_risk?: number;
  initial_stop?: number;
  holding_hours?: number | null;
  intended_risk?: number;
  r_multiple?: number;
  gap_excess_loss?: number;
  risk_utilization?: number;
  direction: PositionDirection;
  signal_time: string;
  entry_time: string;
  exit_time: string | null;
  exit_precision?: 'open' | 'intrabar' | 'close';
  exit_earliest?: string;
  exit_latest?: string;
  entry_price: number;
  exit_price: number;
  quantity: number;
  gross_pnl: number;
  total_costs: number;
  net_pnl: number;
  exit_reason: string;
}

export interface EquityPoint {
  timestamp: string;
  equity: number;
  drawdown_pct?: number;
  benchmark_equity?: number;
}

export interface BacktestResult {
  win_count?: number;
  loss_count?: number;
  break_even_count?: number;
  total_execution_costs?: number;
  total_slippage?: number;
  max_drawdown_bars?: number;
  max_consecutive_wins?: number;
  annualized_volatility_pct?: number;
  request_fingerprint?: string;
  local_series_revision?: number | null;
  compact?: boolean;
  variant?: 'A' | 'B' | 'C';
  effective_end?: string;
  comparison_identity?: Record<string, unknown>;
  comparison_hash?: string;
  signal_diagnostics?: Record<string, number>;
  max_drawdown_days?: number;
  max_consecutive_losses?: number;
  average_duration_hours?: number | null;
  exposure_pct_min?: number | null;
  exposure_pct_max?: number | null;
  by_direction?: Record<string, { trade_count: number; net_pnl: number }>;
  trade_distribution?: {
    percentiles?: number[];
    net_return_pct?: number[];
    r_multiple?: number[];
    largest_gain?: number | null;
    largest_loss?: number | null;
    top_share_positive_pnl?: number | null;
    net_without_largest?: number;
    net_without_top?: number;
    excluded_winners?: number;
  };
  monthly_returns?: { period: string; return_pct: number }[];
  annual_returns?: { period: string; return_pct: number }[];
  venue_rules?: VenueRules | null;
  dataset_revision?: string | number;
  fingerprint?: string;
  availability_digest?: string;
  rejected_entries?: Array<{timestamp: string; reason: string}>;
  experiment_id?: string;
  dataset_id?: string;
  validation?: { issues: string[]; missing_ranges: [string, string][]; missing_count: number };
  adjustment_mode?: string;
  currency?: string | null;
  calendar_estimated?: boolean;
  execution_mode?: 'venue' | 'normalized';
  interval?: BacktestInterval;
  excluded_latest_candle?: boolean;
  history_bars?: number;
  cagr_pct?: number | null;
  calmar_ratio?: number | null;
  buy_hold_return_pct?: number;
  excess_return_pct?: number;
  two_way_turnover_over_starting_capital?: number;
  trading_cost_pct_initial_capital?: number;
  effective_start?: string;
  effective_bars?: number;
  required_warmup_bars?: number;
  available_warmup_bars?: number;
  requested_start?: string | null;
  gross_pnl: number;
  total_maker_fees: number;
  total_taker_fees: number;
  total_fees: number;
  strategy_config: BacktestParameters;
  strategy_indicators: Record<string, number | null>;
  date_range?: { start: string; end: string };
  execution_assumptions?: Record<string, number>;
  executed_at?: string;
  direction_mode?: DirectionMode;
  initial_capital: number;
  final_equity: number;
  net_profit_loss: number;
  net_return_pct: number;
  trade_count: number;
  win_rate_pct: number | null;
  average_winning_trade: number | null;
  average_losing_trade: number | null;
  profit_factor: number | 'infinite' | null;
  expectancy_per_trade: number | null;
  max_drawdown_pct: number | null;
  sharpe_daily_annualized: number | null;
  risk_return_frequency?: string;
  risk_return_observations?: number;
  sortino_daily_annualized: number | null;
  cost_bps_per_side: number;
  trades: BacktestTrade[];
  equity_curve: EquityPoint[];
  limitations: string[];
  symbol: string;
  market: Market;
  instrument?: Instrument | null;
  source: string;
  strategy: string;
  strategy_id?: string;
  strategy_version: string;
  evaluation_status?: 'traded' | 'entries_rejected' | 'signals_filtered' | 'no_trades';
  data_adjusted: boolean | null;
  adjustment_status?: AdjustmentStatus;
  data_quality_policy?: BacktestDataQualityPolicy;
  data_quality_warning?: string | null;
}

export interface BacktestPreflight {
  request_fingerprint: string;
  local_series_revision: number;
  runnable: boolean;
  data_quality_status?: 'blocked' | 'verified_local' | 'pending_validation';
  blocking_issues: string[];
  warnings: string[];
  required_warmup: number;
  minimum_observations: number;
  estimated_available_observations: number | null;
  earliest_local: string | null;
  latest_confirmed: string | null;
  provider_retention_start: string | null;
  recommended_start: string | null;
}

export interface BacktestJob<Result = BacktestResult> {
  experiment_id?: string | null;
  id: string;
  stage: string;
  label: string;
  elapsed_seconds: number;
  trials_processed?: number | null;
  trials_planned?: number | null;
  trials_failed?: number | null;
  result: Result | null;
  error: { status: number; detail: unknown } | null;
}

export interface StudyResult {
  kind: 'study';
  trial_budget: number;
  criterion: string;
  qualification: 'untested';
  study_status: 'completed' | 'partially_completed' | 'no_valid_trials';
  holdout_visibility: Record<string, string>;
  trial_counts: Record<string, number>;
  reused_trials: number;
  failed_trials: number;
  failures: { experiment_id: string; message: string }[];
  trials: {
    study_id: string; experiment_id: string; instrument_id: string; fold: number; trial: number;
    stage: 'train' | 'validation' | 'holdout'; variant: string; error?: string;
    boundary: string; corrected_alpha: number;
    out_of_sample_change_pct_points?: number;
    config: BacktestParameters;
    metrics?: { net_return_pct: number; max_drawdown_pct: number; trade_count: number; sharpe_annualized: number | null };
  }[];
}

export interface RegisteredDataset {
  kind: 'research_dataset';
  dataset_id: string;
  symbol: string;
  interval: BacktestInterval;
  observation_count: number;
}

export interface StrategyDefinition {
  id: string; name: string; version: string; intervals: BacktestInterval[];
  direction_modes?: DirectionMode[];
  execution_modes?: string[];
  constraints?: [string, string][];
  conditional_fields?: Record<string, string[]>;
  search_space?: Record<string, (number | boolean | string)[]>;
  parameters: { properties: Record<string, {
    type: string; title?: string; default?: number | boolean | string; minimum?: number;
    exclusiveMinimum?: number; maximum?: number; exclusiveMaximum?: number; description?: string; enum?: string[];
  }>; required?: string[] };
}

export interface BacktestRegistry {
  strategies: StrategyDefinition[];
  variants: Record<string, { parameters: BacktestParameters; qualification: string }>;
}

export interface Transaction {
  direction?: PositionDirection;
  action?: 'OPEN' | 'CLOSE';
  activity?: 'OPEN' | 'INCREASE' | 'CLOSE';
  id: number;
  symbol: string;
  market: Market;
  side: Side;
  intent?: TransactionIntent;
  quantity: number;
  price: number;
  amount?: number;
  actual_amount?: number;
  remaining_amount?: number;
  trade_time: string;
  currency: string;
  fees: number;
  notes: string | null;
  instrument_id?: string;
  instrument_name?: string;
  name?: string;
  exchange?: string;
  asset_type?: AssetType;
  provider?: string;
  provider_symbol?: string;
  quote_provider?: string;
  quote_time?: string | null;
  quote_type?: string;
  quote_status?: string;
  quote_currency?: string;
  realised_pnl?: number;
  unit_cost?: number;
  cost_basis_added?: number;
  cost_basis_consumed?: number;
  proceeds?: number;
}

export interface TransactionsResponse {
  transactions: Transaction[];
  mode: string;
  accounting_method?: string;
  order_execution?: boolean;
}

export interface TransactionRequest {
  recorded_price?: string;
  instrument_id: string;
  intent?: TransactionIntent;
  direction?: PositionDirection;
  action?: 'OPEN' | 'CLOSE';
  lifecycle_id?: number | null;
  side?: Side;
  amount?: number | string;
  preview_id?: string;
  currency?: string;
  fees: number | string;
  close_all?: boolean;
  close_quantity?: number | string | null;
  notes?: string | null;
  idempotency_key: string;
}

export type TransactionPreviewRequest = Omit<TransactionRequest, 'idempotency_key' | 'preview_id'>;

export interface TradingRules {
  quantity_step: number;
  min_quantity: number;
  max_quantity: number | null;
  min_notional: number;
  fractional: boolean;
  source: string;
  is_fallback?: boolean;
}

export interface TransactionPreviewResponse {
  estimated_realized_pnl?: number | null;
  preview_id?: string;
  expires_at?: string;
  created_at?: string;
  ledger_revision?: number;
  valid: boolean;
  error: string | null;
  side?: Side;
  intent?: TransactionIntent;
  instrument?: Instrument;
  quote?: Quote;
  trading_rules?: TradingRules;
  requested_amount?: number;
  quantity?: number;
  actual_amount?: number;
  remaining_amount?: number;
  fees?: number;
  total_cash_cost?: number | null;
  net_proceeds?: number | null;
  available_quantity?: number | null;
  max_sell_amount?: number | null;
  max_sell_quantity?: number | null;
  max_close_amount?: number | null;
  remaining_holding_quantity?: number | null;
  close_quantity?: number | null;
  close_all?: boolean;
  currency?: string;
  accounting_note?: string | null;
  warnings?: string[];
  price_note?: string;
}

export interface Position {
  quantity_decimal?: string;
  cost_basis_decimal?: string;
  position_id?: string;
  lifecycle_id?: number | null;
  entry_notional?: number;
  average_entry_price?: number | null;
  total_opened?: number;
  total_closed?: number;
  entry_fees?: number;
  exit_fees?: number;
  instrument_id: string;
  symbol: string;
  name: string;
  market: Market;
  exchange: string;
  currency: string;
  asset_type: AssetType;
  provider: string;
  provider_symbol: string;
  position_side?: PositionDirection | null;
  direction?: PositionDirection | null;
  quantity: number;
  absolute_quantity?: number;
  average_cost: number;
  cost_basis: number;
  realised_pnl: number;
  current_price: number | null;
  market_value: number | null;
  unrealized_pnl: number | null;
  return_pct: number | null;
  day_change: number | null;
  day_change_pct: number | null;
  total_bought: number;
  total_sold: number;
  fees_total: number;
  buy_fees: number;
  sell_fees: number;
  lot_count: number;
  quote: Quote | null;
  valuation_error: string | null;
}

export interface PortfolioSummary {
  ledger_revision: number;
  markets: Record<string, { opening_notional: number; realised_pnl: number; net_profit: number | null; net_profit_pct: number | null }>;
  total_trades_taken: number;
  completed_trade_count: number;
  combined_profit_factor: number | null;
  profit_factor_status: 'finite' | 'infinite' | 'undefined' | 'incomplete';
  profit_factor_result: 'finite' | 'infinite' | 'undefined';
}

export interface PositionsResponse {
  positions: Position[];
  summary?: PortfolioSummary;
  accounting_method: string;
  note: string;
}

export interface PositionLot {
  transaction_id: number;
  acquired_at: string;
  original_quantity: number;
  remaining_quantity: number;
  unit_cost: number;
  unit_proceeds?: number | null;
  price: number;
  fees_allocated: number;
  remaining_cost_basis: number;
}

export interface PositionTotals {
  total_bought: number;
  total_sold: number;
  buy_fees: number;
  sell_fees: number;
  fees_total: number;
  realised_pnl: number;
  remaining_cost_basis: number;
  average_cost: number;
  position_side?: PositionDirection | null;
  long_lot_count?: number;
  short_lot_count?: number;
}

export interface PositionDetailResponse {
  instrument_id: string;
  position: Position;
  purchase_history: Transaction[];
  sale_history: Transaction[];
  short_history?: Transaction[];
  transactions: Transaction[];
  remaining_lots: PositionLot[];
  totals: PositionTotals;
  candles: Candle[];
  candle_source: string | null;
  candle_error: string | null;
  ledger_revision: number;
  accounting_method: string;
}

export interface AddTransactionResponse {
  transaction: Transaction;
  instrument: Instrument | null;
  quote: Quote | null;
  quote_error: string | null;
  quote_available: boolean;
  calculation?: Record<string, unknown> | null;
  trading_rules?: TradingRules | null;
  duplicate?: boolean;
  position: Position | null;
  positions: Position[];
  summary: PortfolioSummary;
  transactions: Transaction[];
  accounting_method: string;
  order_execution: boolean;
  price_note?: string;
}

export interface InstrumentResolutionResponse {
  query: string;
  normalized: string;
  status: InstrumentRecognitionStatus;
  message: string | null;
  instrument: Instrument | null;
  candidates: InstrumentCandidate[];
  items?: InstrumentCandidate[];
  count: number;
  recognized?: RecognizedAsset | null;
  resolved: boolean;
}

export interface InstrumentSearchResponse extends InstrumentResolutionResponse {
  items: InstrumentCandidate[];
}

export type TechnicalAction = 'Buy' | 'Sell' | 'Neutral' | 'Unavailable';

export type TechnicalAssessment = 'Strong Buy' | 'Buy' | 'Neutral' | 'Sell' | 'Strong Sell' | '-';

export interface TechnicalRow {
  key: string;
  name: string;
  field: string;
  group: 'oscillators' | 'moving_averages';
  value: number | null;
  rating: -1 | 0 | 1 | null;
  action: TechnicalAction;
  precision: number;
  parameters: Record<string, number | string>;
  details: Record<string, number | null>;
}

export interface TechnicalCounts {
  action: TechnicalAssessment;
  score: number | null;
  sell: number;
  neutral: number;
  buy: number;
  available: number;
  unavailable: number;
  total: number;
}

export interface TechnicalSummaryResponse {
  symbol: string;
  market: Market;
  exchange: string | null;
  interval: string;
  instrument?: Instrument | null;
  price_metadata?: PriceMetadata | null;
  source: string;
  is_adjusted: boolean | null;
  adjustment_status?: AdjustmentStatus;
  is_stale: boolean;
  as_of: string;
  fingerprint: string;
  close: number;
  candle_count: number;
  latest_candle_timestamp: string;
  last_candle_confirmed: boolean | null;
  oscillators: TechnicalRow[];
  moving_averages: TechnicalRow[];
  summary: {
    oscillators: TechnicalCounts;
    moving_averages: TechnicalCounts;
    overall: TechnicalCounts;
  };
  source_name: string;
  source_version: string;
  source_url: string;
  dependency: string;
  calculation_timestamp: string;
  cache_hit: boolean;
  cache_ttl_seconds: number;
  method: string;
}

export interface AnalyticsProvenance {
  instrument_id: string | null;
  symbol: string;
  market: Market;
  exchange: string | null;
  interval: string;
  source: string;
  is_adjusted: boolean | null;
  adjustment_status?: AdjustmentStatus;
  candle_count: number;
  latest_candle_timestamp: string;
  last_candle_confirmed: boolean | null;
  candle_status: 'confirmed' | 'unconfirmed' | 'unknown';
  ohlcv_fingerprint: string;
  calculation_timestamp: string | null;
  snapshot_generated_at: string;
  technical_rating_source: string;
  technical_rating_version: string;
  technical_rating_dependency: string;
  data_freshness: 'fresh' | 'stale';
  indicator_available: number;
  indicator_total: number;
  indicator_unavailable: number;
  technical_rating_cache_hit: boolean;
  history_truncated?: boolean;
  history_pages?: number | null;
  forming_bar_excluded?: boolean;
  price_metadata?: PriceMetadata | null;
}

export interface AnalyticsSnapshotResponse {
  snapshot_id: string;
  generated_at: string;
  symbol: string;
  market: Market;
  exchange: string | null;
  interval: string;
  source: string;
  is_adjusted: boolean | null;
  adjustment_status?: AdjustmentStatus;
  fingerprint: string;
  price_metadata?: PriceMetadata | null;
  history_truncated?: boolean;
  history_pages?: number | null;
  analysis: AnalysisResponse;
  indicator_series: IndicatorSeriesResponse;
  technical_ratings: TechnicalSummaryResponse;
  provenance: AnalyticsProvenance;
}
