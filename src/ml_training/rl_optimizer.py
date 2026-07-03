import math
import time
from typing import Dict, Any, List, Optional, Tuple

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.rl_models import AVVEnvConfig, WalkForwardWindow

logger = setup_logger(__name__)


class AVVEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, feature_matrix: np.ndarray, config: Optional[AVVEnvConfig] = None):
        super().__init__()
        self._config = config or AVVEnvConfig()
        self._feature_matrix = feature_matrix
        self._n_features = feature_matrix.shape[1] if len(feature_matrix.shape) > 1 else 1
        self._window_size = self._config.window_size

        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf,
            shape=(self._window_size, self._n_features),
            dtype=np.float64,
        )
        self.action_space = spaces.Box(
            low=np.array([-1.0, -1.0, -1.0], dtype=np.float64),
            high=np.array([1.0, 1.0, 1.0], dtype=np.float64),
        )

        self._current_step = 0
        self._capital = self._config.initial_capital
        self._peak_capital = self._capital
        self._pnl_history: List[float] = []
        self._returns_history: List[float] = []

    def reset(self, seed: Optional[int] = None, options: Optional[Dict] = None):
        super().reset(seed=seed)
        self._current_step = self._window_size
        self._capital = self._config.initial_capital
        self._peak_capital = self._capital
        self._pnl_history = []
        self._returns_history = []
        obs = self._get_observation()
        return obs, {}

    def step(self, action: np.ndarray):
        margin_ratio = abs(action[0]) * 0.5
        margin_ratio = min(margin_ratio, self._config.max_margin_ratio)

        theoretical_pnl = action[0] * 0.01 * self._capital * margin_ratio / self._config.max_margin_ratio

        taker_fee = abs(theoretical_pnl) * 0.0005 * self._config.taker_fee_multiplier
        net_pnl = theoretical_pnl - taker_fee

        if self._is_extreme_iv():
            tick_size = 0.5
            slippage_ticks = np.random.randint(self._config.slippage_ticks[0], self._config.slippage_ticks[1] + 1)
            slippage_cost = slippage_ticks * tick_size * margin_ratio / self._config.max_margin_ratio * 0.001 * self._capital
            net_pnl -= slippage_cost

        self._capital += net_pnl
        self._peak_capital = max(self._peak_capital, self._capital)
        self._pnl_history.append(net_pnl)
        ret = net_pnl / max(self._capital - net_pnl, 1.0)
        self._returns_history.append(ret)

        max_drawdown = (self._peak_capital - self._capital) / self._peak_capital if self._peak_capital > 0 else 0.0

        if max_drawdown > self._config.death_penalty_threshold:
            reward = self._config.death_penalty_reward
            terminated = True
            logger.warn("death_penalty_triggered", max_drawdown=max_drawdown, step=self._current_step)
        else:
            reward = self._compute_sortino()
            terminated = False

        self._current_step += 1
        truncated = self._current_step >= len(self._feature_matrix) - 1
        obs = self._get_observation()

        return obs, reward, terminated, truncated, {"max_drawdown": max_drawdown, "capital": self._capital, "margin_ratio": margin_ratio}

    def _get_observation(self) -> np.ndarray:
        start = max(0, self._current_step - self._window_size)
        end = self._current_step
        window = self._feature_matrix[start:end]
        if len(window) < self._window_size:
            pad = np.zeros((self._window_size - len(window), self._n_features))
            window = np.vstack([pad, window])
        return window

    def _compute_sortino(self) -> float:
        if len(self._returns_history) < 2:
            return 0.0
        returns = np.array(self._returns_history[-min(len(self._returns_history), 126):])
        target = self._config.sortino_target_return
        downside = returns[returns < target] - target
        if len(downside) == 0:
            return min(10.0, float(np.mean(returns) - target) / 1e-6)
        downside_std = np.sqrt(np.mean(downside ** 2))
        if downside_std < 1e-10:
            return 10.0
        sortino = (np.mean(returns) - target) / downside_std
        return float(np.clip(sortino, -10.0, 10.0))

    def _is_extreme_iv(self) -> bool:
        if self._n_features < 1 or self._current_step >= len(self._feature_matrix):
            return False
        iv_col = self._feature_matrix[:self._current_step, 0]
        if len(iv_col) < 10:
            return False
        threshold = np.percentile(iv_col, self._config.extreme_iv_percentile)
        current_iv = self._feature_matrix[min(self._current_step, len(self._feature_matrix) - 1), 0]
        return current_iv > threshold


class WalkForwardValidator:
    def __init__(self, train_months: int = 6, val_months: int = 1, embargo_days: int = 0):
        self._train_months = train_months
        self._val_months = val_months
        self._embargo_days = embargo_days

    def generate_windows(self, dates: np.ndarray) -> List[WalkForwardWindow]:
        if len(dates) == 0:
            return []
        windows = []
        sorted_dates = np.sort(dates)
        start = sorted_dates[0]
        end = sorted_dates[-1]

        current_train_start = start
        while True:
            import datetime
            if isinstance(current_train_start, (str, np.str_)):
                current_train_start_dt = datetime.datetime.strptime(str(current_train_start), "%Y-%m-%d")
            elif hasattr(current_train_start, 'astype') and np.issubdtype(type(current_train_start), np.datetime64):
                current_train_start_dt = current_train_start.astype(datetime.datetime)
            else:
                current_train_start_dt = current_train_start

            train_end_dt = current_train_start_dt + datetime.timedelta(days=self._train_months * 30)
            val_start_dt = train_end_dt + datetime.timedelta(days=self._embargo_days)
            val_end_dt = val_start_dt + datetime.timedelta(days=self._val_months * 30)

            end_str = str(end)
            val_end_str = str(val_end_dt.date()) if hasattr(val_end_dt, 'date') else str(val_end_dt)
            if val_end_str > end_str:
                break

            def _to_str(dt):
                if isinstance(dt, datetime.datetime):
                    return str(dt.date())
                return str(dt)

            windows.append(WalkForwardWindow(
                train_start=_to_str(current_train_start_dt),
                train_end=_to_str(train_end_dt),
                val_start=_to_str(val_start_dt),
                val_end=_to_str(val_end_dt),
                embargo_days=self._embargo_days,
            ))
            current_train_start = val_start_dt

        return windows