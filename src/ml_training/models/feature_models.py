from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureMatrixSchema:
    date: str = ""
    atm_iv_30d: float = 0.0
    delta_skew_25: float = 0.0
    stablecoin_mcap: float = 0.0
    dgs10: float = 0.0
    funding_rate: float = 0.0
    oi: float = 0.0
    spx: float = 0.0
    vix: float = 0.0
    mvrv_zscore: float = 0.0
    dvol: float = 0.0


FEATURE_NAMES = [
    "date", "atm_iv_30d", "delta_skew_25", "stablecoin_mcap", "dgs10",
    "funding_rate", "oi", "spx", "vix", "mvrv_zscore", "dvol",
]

FEATURE_COLUMNS_NUMERIC = [
    "atm_iv_30d", "delta_skew_25", "stablecoin_mcap", "dgs10",
    "funding_rate", "oi", "spx", "vix", "mvrv_zscore", "dvol",
]