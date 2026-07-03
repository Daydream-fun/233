export interface HmmState {
  probabilities: {
    panic: number;
    bull_trend: number;
    chop: number;
    bubble: number;
  };
  current_regime: string;
  confidence: number;
  timestamp: number;
}

export interface ObiData {
  value: number;
  sniper_mode: boolean;
  timestamp: number;
}

export interface RiskData {
  margin_ratio: number;
  margin_ratio_max: number;
  net_delta: number;
  net_delta_max: number;
  timestamp: number;
}

export interface NlpData {
  sentiment_score: number;
  hawk_dove_index: number;
  timestamp: number;
}

export interface RlParams {
  hmm_smoothing_coefficient: number;
  kama_efficiency_sensitivity: number;
  iv_delta_slope: number;
  max_margin_ratio: number;
  max_delta_abs: number;
  soft_update_tau: number;
  prior_strength_alpha: number;
}

export interface StrategyAgent {
  id: string;
  name: string;
  enabled: boolean;
  condition: string;
}

export interface OrderBookLevel {
  price: number;
  size: number;
}

export interface OrderBookData {
  symbol: string;
  bids: OrderBookLevel[];
  asks: OrderBookLevel[];
  timestamp: number;
}

export interface OptionQuote {
  symbol: string;
  strike: number;
  expiry: number;
  option_type: "call" | "put";
  bid: number;
  ask: number;
  implied_vol: number;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  vanna: number;
  charm: number;
  vomma: number;
}

export interface GreeksVectorized {
  delta: number[];
  gamma: number[];
  theta: number[];
  vega: number[];
  rho: number[];
  vanna: number[];
  charm: number[];
  vomma: number[];
}

export interface LogEntry {
  timestamp: string;
  source: string;
  level: "INFO" | "WARNING" | "CRITICAL" | "DEBUG";
  payload: string;
}

export interface ExecutionEntry {
  symbol: string;
  side: "buy" | "sell";
  size: number;
  price: number;
  obi: number;
}

export interface ExchangeKeyStatus {
  configured: boolean;
  verified: boolean;
}

export interface SystemConfig {
  redis_host: string;
  redis_port: number;
  redis_password: string | null;
  exchange_api_keys: Record<string, ExchangeKeyStatus>;
  data_density: "high" | "normal";
  contrast_level: "deep" | "dim";
  audio_alerts: boolean;
}

export interface SystemStatus {
  build: string;
  kernel_status: "ONLINE" | "OFFLINE" | "DEGRADED";
  uptime: string;
  memory_usage: string;
  services: {
    data_ingestion: boolean;
    hmm_engine: boolean;
    rl_optimizer: boolean;
    redis_bus: boolean;
  };
}

export interface MacroIndicator {
  vix: number;
  dgs10: number;
  spx: number;
  timestamp: number;
}

export interface WalkForwardWindow {
  train_start: string;
  train_end: string;
  val_start: string;
  val_end: string;
  embargo_days: number;
}

export interface PpoTrainingStatus {
  current_window: number;
  total_windows: number;
  best_sortino: number;
  is_training: boolean;
}

export interface PositionData {
  schema_version: string;
  symbol: string;
  account_type: string;
  side: "buy" | "sell";
  quantity: number;
  entry_price: number;
  current_price: number;
  unrealized_pnl: number;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  dte: number;
}

export interface AuditLogEntry {
  timestamp: string | number;
  level?: string;
  module?: string;
  message?: string;
  details?: any;
  source?: string;
}

export interface RiskConfig {
  strategy?: object;
  execution?: object;
  doom_hedge?: object;
  rl?: object;
}

export interface HistogramStats {
  count: number;
  sum: number;
  avg: number;
  p50: number;
  p95: number;
  p99: number;
}

export interface MetricsData {
  uptime_seconds: number;
  counters: Record<string, number>;
  gauges: Record<string, number>;
  histograms: Record<string, HistogramStats>;
}

export type WsChannel = "ob:" | "hmm:" | "strategy:" | "rl:" | "nlp:" | "system:";
