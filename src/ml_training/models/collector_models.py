from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class CollectorConfig:
    interval_hours: int = 4
    exchanges: Tuple[str, ...] = ("deribit", "binance")
    storage_format: str = "parquet"
    write_mode: str = "append"

    def __post_init__(self):
        if self.write_mode != "append":
            raise AssertionError(f"write_mode must be 'append', got '{self.write_mode}'")