import os
import gzip
import math
import random
from datetime import datetime, timedelta
from typing import List, Dict, Any

import numpy as np
from scipy.stats import norm

from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)


class SyntheticDataGenerator:
    def __init__(self, seed: int = 42):
        self._rng = np.random.RandomState(seed)
        random.seed(seed)

    def generate_month(
        self, month: str, n_days: int = 30, n_strikes: int = 15
    ) -> List[Dict[str, Any]]:
        rows = []
        month_dt = datetime.strptime(month, "%Y-%m")
        year_frac = (month_dt.year - 2019) / 7.0

        base_btc = 8000 + year_frac * 60000 + self._rng.randn() * 5000
        base_vol = 0.80 - year_frac * 0.40 + self._rng.randn() * 0.05
        base_vol = max(0.25, min(base_vol, 1.2))

        for day in range(n_days):
            dt = month_dt + timedelta(days=day)
            if dt.month != month_dt.month:
                break

            ts = dt.timestamp()
            S = base_btc * (1 + self._rng.randn() * 0.02)
            S = max(1000, S)
            sigma_base = base_vol * (1 + self._rng.randn() * 0.05)

            strikes = np.linspace(S * 0.7, S * 1.3, n_strikes)
            for K in strikes:
                for otype in ["call", "put"]:
                    dte = random.choice([7, 14, 21, 30, 60, 90])
                    T = dte / 365.25
                    r = 0.05
                    sigma = sigma_base * (1 + abs(K - S) / S * 0.3)

                    d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (
                        sigma * math.sqrt(T)
                    )
                    d2 = d1 - sigma * math.sqrt(T)

                    if otype == "call":
                        price = S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
                    else:
                        price = K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)

                    if price <= 0.5:
                        continue

                    bid = price * (1 - self._rng.uniform(0.005, 0.02))
                    ask = price * (1 + self._rng.uniform(0.005, 0.02))

                    expiry_ts = ts + dte * 86400

                    rows.append(
                        {
                            "timestamp": ts,
                            "instrument_name": f"BTC-{dte}D-{int(K)}-{otype[0].upper()}",
                            "underlying_price": round(S, 2),
                            "strike": round(K, 2),
                            "option_type": otype,
                            "expiry_ts": expiry_ts,
                            "mark_price": round(price, 4),
                            "best_bid": round(bid, 4),
                            "best_ask": round(ask, 4),
                            "open_interest": round(self._rng.uniform(100, 5000), 0),
                        }
                    )

        return rows

    @staticmethod
    def write_csv_gz(path: str, rows: List[Dict[str, Any]]) -> None:
        if not rows:
            return
        header = "timestamp,instrument_name,underlying_price,strike,option_type,expiry_ts,mark_price,best_bid,best_ask,open_interest"
        lines = [header]
        for row in rows:
            lines.append(
                f"{row['timestamp']},{row['instrument_name']},"
                f"{row['underlying_price']},{row['strike']},"
                f"{row['option_type']},{row['expiry_ts']},"
                f"{row['mark_price']},{row['best_bid']},"
                f"{row['best_ask']},{row['open_interest']}"
            )
        content = "\n".join(lines)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(content)

    def generate_all_months(
        self, start: str = "2019-06", end: str = "2026-06", output_dir: str = "/tmp/raw_data"
    ) -> str:
        from dateutil.relativedelta import relativedelta

        os.makedirs(output_dir, exist_ok=True)
        current = datetime.strptime(start, "%Y-%m")
        end_dt = datetime.strptime(end, "%Y-%m")
        total_months = 0

        while current <= end_dt:
            month_str = current.strftime("%Y-%m")
            rows = self.generate_month(month_str)
            path = os.path.join(output_dir, f"{month_str}.csv.gz")
            self.write_csv_gz(path, rows)
            total_months += 1
            logger.info(
                "synthetic_month_generated",
                month=month_str,
                rows=len(rows),
            )
            current = current + relativedelta(months=1)

        logger.info("synthetic_data_complete", total_months=total_months)
        return output_dir