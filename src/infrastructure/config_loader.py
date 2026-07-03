import os
from pathlib import Path
from typing import List, Optional, Tuple

import yaml
from pydantic import BaseModel, Field


class SystemSettings(BaseModel):
    name: str = "AVV 2.0"
    log_level: str = "INFO"
    data_dir: str = "./data"
    log_dir: str = "./data/logs"


class ExchangeSettings(BaseModel):
    name: str = "okx"
    sandbox_mode: bool = False
    rate_limit_per_2s: int = 20
    timeout_ms: int = 10000


class OKXSettings(BaseModel):
    option_underlying: str = "BTC-USD"
    option_instrument_prefix: str = "BTC-USD-"
    tick_size: float = 0.5


class DataIngestionSettings(BaseModel):
    spot_symbol: str = "BTC/USDT"
    fetch_interval_seconds: int = 60
    max_fetch_time_seconds: int = 5
    retry_delays: List[int] = Field(default_factory=lambda: [1, 2, 4])
    degraded_expiry_hours: int = 24
    coinglass_api_base: str = "https://open-api.coinglass.com"
    macro_api_base: str = "https://fred.stlouisfed.org"


class HMMSettings(BaseModel):
    n_components: int = 4
    inference_interval_hours: int = 4
    max_iterations: int = 500
    convergence_tolerance: float = 1.0e-6
    min_training_data_days: int = 365
    model_path: str = "./data/models/hmm_model.pkl"
    kama_period: int = 10
    kama_fast_period: int = 2
    kama_slow_period: int = 30


class NLPSettings(BaseModel):
    parse_timeout_seconds: int = 60
    sentiment_range: Tuple[float, float] = (-1.0, 1.0)
    hawk_dove_range: Tuple[float, float] = (-1.0, 1.0)
    redis_key_sentiment: str = "nlp:sentiment_score"
    redis_key_hawk_dove: str = "nlp:hawk_dove_index"
    redis_key_parse_queue: str = "nlp:parse:queue"
    redis_ttl_hours: int = 24


class BayesianPriorSettings(BaseModel):
    strength_alpha: float = 0.2
    alpha_min: float = 0.0
    alpha_max: float = 0.5


class StrategySettings(BaseModel):
    confidence_threshold: float = 0.75
    ivr_extreme_threshold: float = 80.0
    extreme_delta_min: float = 0.05
    extreme_delta_max: float = 0.10
    skew_threshold: float = 0.05
    max_spread_width_multiplier: float = 3.0
    sandbox_timeout_seconds: int = 10
    min_profit_ratio: float = 1.5
    max_loss_pct: float = 0.08
    max_net_delta_abs: float = 0.30


class PeggedSORSettings(BaseModel):
    max_wait_seconds: int = 300
    step_interval_seconds: int = 5
    decay_approach_factor: float = 0.5


class OBISettings(BaseModel):
    sniper_threshold: float = -0.8
    exit_sniper_threshold: float = -0.5
    maker_only_range: Tuple[float, float] = (-0.3, 0.3)
    stale_data_threshold_seconds: int = 2
    force_maker_delay_seconds: int = 30
    slippage_protection_pct: float = 0.02


class ThetaGammaCutSettings(BaseModel):
    check_interval_seconds: int = 30
    profit_take_threshold: float = 0.50
    force_roll_dte: int = 21
    roll_retry_interval_minutes: int = 5
    roll_max_retries: int = 12


class ExecutionSettings(BaseModel):
    pegged_sor: PeggedSORSettings = Field(default_factory=PeggedSORSettings)
    obi: OBISettings = Field(default_factory=OBISettings)
    theta_gamma_cut: ThetaGammaCutSettings = Field(default_factory=ThetaGammaCutSettings)


class DoomHedgeSettings(BaseModel):
    allocation_rate_min: float = 0.05
    allocation_rate_max: float = 0.10
    put_delta_max: float = 0.02
    put_min_dte: int = 180
    daily_retry_on_failure: bool = True
    failure_alert_days: int = 7


class RLSettings(BaseModel):
    algorithm: str = "PPO"
    optimization_interval_days: int = 7
    soft_update_tau: float = 0.1
    max_margin_ratio: float = 0.15
    max_delta_abs: float = 0.30
    param_file: str = "./config/rl_params.json"
    hot_load_check_seconds: int = 5
    ppo_learning_rate: float = 3.0e-4
    total_timesteps: int = 10000


class RedisSettings(BaseModel):
    host: str = "localhost"
    port: int = 6379
    db: int = 0
    password: Optional[str] = None


class HummingbotAdapterSettings(BaseModel):
    okx_ws_url: str = "wss://ws.okx.com:8443/ws/v5/public"
    okx_ws_sandbox_url: str = "wss://wspap.okx.com:8443/ws/v5/public?brokerId=9999"
    deribit_ws_url: str = "wss://www.deribit.com/ws/api/v2"
    deribit_ws_test_url: str = "wss://test.deribit.com/ws/api/v2"
    ping_interval_seconds: int = 15
    reconnect_max_attempts: int = 10
    reconnect_base_delay_seconds: float = 1.0
    reconnect_max_delay_seconds: float = 30.0


class LabelSwitchingSettings(BaseModel):
    consistency_threshold: float = 0.8


class PurgedKFoldSettings(BaseModel):
    n_splits: int = 5
    embargo_days: int = 5
    min_train_days: int = 180


class PersistenceSettings(BaseModel):
    sqlite_path: str = "./data/avv2.db"
    parquet_dir: str = "./data/historical"
    audit_log_dir: str = "./data/logs"
    data_retention_days: int = 180
    audit_retention_days: int = 90


class Settings(BaseModel):
    system: SystemSettings = Field(default_factory=SystemSettings)
    exchange: ExchangeSettings = Field(default_factory=ExchangeSettings)
    okx: OKXSettings = Field(default_factory=OKXSettings)
    data_ingestion: DataIngestionSettings = Field(default_factory=DataIngestionSettings)
    hmm: HMMSettings = Field(default_factory=HMMSettings)
    nlp: NLPSettings = Field(default_factory=NLPSettings)
    bayesian_prior: BayesianPriorSettings = Field(default_factory=BayesianPriorSettings)
    strategy: StrategySettings = Field(default_factory=StrategySettings)
    execution: ExecutionSettings = Field(default_factory=ExecutionSettings)
    doom_hedge: DoomHedgeSettings = Field(default_factory=DoomHedgeSettings)
    rl: RLSettings = Field(default_factory=RLSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    hummingbot_adapter: HummingbotAdapterSettings = Field(default_factory=HummingbotAdapterSettings)
    label_switching_detector: LabelSwitchingSettings = Field(default_factory=LabelSwitchingSettings)
    purged_kfold: PurgedKFoldSettings = Field(default_factory=PurgedKFoldSettings)
    persistence: PersistenceSettings = Field(default_factory=PersistenceSettings)


def _load_dotenv(env_path: Optional[str] = None) -> None:
    if env_path is None:
        env_path = os.getenv("ENV_FILE", ".env")
    path = Path(env_path)
    if not path.exists():
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("\"'")
            if key and key not in os.environ:
                os.environ[key] = value


def _apply_env_overrides(settings_dict: dict) -> dict:
    env_mapping = {
        "AVV_REDIS_HOST": ("redis", "host"),
        "AVV_REDIS_PORT": ("redis", "port"),
        "AVV_REDIS_DB": ("redis", "db"),
        "AVV_REDIS_PASSWORD": ("redis", "password"),
        "AVV_EXCHANGE_NAME": ("exchange", "name"),
        "AVV_SANDBOX_MODE": ("exchange", "sandbox_mode"),
        "AVV_LOG_LEVEL": ("system", "log_level"),
        "AVV_DATA_DIR": ("system", "data_dir"),
        "AVV_SQLITE_PATH": ("persistence", "sqlite_path"),
        "AVV_PARQUET_DIR": ("persistence", "parquet_dir"),
    }
    for env_key, path in env_mapping.items():
        value = os.getenv(env_key)
        if value is not None:
            section, field_name = path
            if section not in settings_dict:
                settings_dict[section] = {}
            if value.lower() in ("true", "1", "yes"):
                value = True
            elif value.lower() in ("false", "0", "no"):
                value = False
            else:
                try:
                    value = int(value)
                except ValueError:
                    try:
                        value = float(value)
                    except ValueError:
                        pass
            settings_dict[section][field_name] = value
    return settings_dict


def load_settings(config_path: Optional[str] = None) -> Settings:
    _load_dotenv()
    if config_path is None:
        config_path = os.getenv("AVV_CONFIG_PATH", "./config/settings.yaml")
    path = Path(config_path)
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    else:
        raw = {}
    raw = _apply_env_overrides(raw)
    return Settings(**raw)