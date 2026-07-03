import time
from typing import Any, Dict, Optional, Tuple

import gymnasium as gym
import numpy as np
import structlog
from gymnasium import spaces
from stable_baselines3 import PPO

from src.layer5_evolution.parameter_moat import ParameterMoat
from src.layer5_evolution.ema_soft_updater import EMASoftUpdater


class TradingOptEnv(gym.Env):

    metadata = {"render_modes": []}

    def __init__(
        self,
        observation_dim: int = 4,
        action_dim: int = 3,
    ) -> None:
        super().__init__()
        self.observation_space = spaces.Box(
            low=-np.inf,
            high=np.inf,
            shape=(observation_dim,),
            dtype=np.float64,
        )
        self.action_space = spaces.Box(
            low=-1.0,
            high=1.0,
            shape=(action_dim,),
            dtype=np.float64,
        )
        self._state = np.zeros(observation_dim, dtype=np.float64)
        self._step_count = 0
        self._max_steps = 1000

    def reset(
        self,
        seed: Optional[int] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        super().reset(seed=seed)
        self._state = np.zeros(self.observation_space.shape[0], dtype=np.float64)
        self._step_count = 0
        return self._state.copy(), {}

    def step(self, action: np.ndarray) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        self._step_count += 1
        sharpe_ratio = max(self._state[0], 1e-8)
        tail_risk_ratio = self._state[3]
        reward = -tail_risk_ratio / sharpe_ratio
        terminated = False
        truncated = self._step_count >= self._max_steps
        return self._state.copy(), float(reward), terminated, truncated, {}

    def inject_observation(self, observation: np.ndarray) -> None:
        self._state = np.clip(
            observation,
            self.observation_space.low,
            self.observation_space.high,
        )


class RLOptimizer:

    def __init__(
        self,
        current_params: Optional[Dict[str, float]] = None,
        total_timesteps: int = 10000,
        ppo_learning_rate: float = 3e-4,
        ppo_n_steps: int = 2048,
        ppo_batch_size: int = 64,
        ppo_n_epochs: int = 10,
        ppo_gamma: float = 0.99,
        ppo_clip_range: float = 0.2,
    ) -> None:
        self._logger = structlog.get_logger("rl_optimizer")
        self._current_params = dict(current_params) if current_params else {}
        self._total_timesteps = total_timesteps
        self._ppo_config = {
            "learning_rate": ppo_learning_rate,
            "n_steps": ppo_n_steps,
            "batch_size": ppo_batch_size,
            "n_epochs": ppo_n_epochs,
            "gamma": ppo_gamma,
            "clip_range": ppo_clip_range,
        }
        self._env = TradingOptEnv(observation_dim=4, action_dim=3)
        self._moat = ParameterMoat()
        self._ema_updater = EMASoftUpdater(tau=0.1)
        self._model: Optional[PPO] = None
        self._last_optimization_time: float = 0.0
        self._optimization_count: int = 0

    def _build_observation(
        self,
        sharpe_ratio: float,
        max_drawdown: float,
        win_rate: float,
        tail_risk_ratio: float,
    ) -> np.ndarray:
        return np.array(
            [sharpe_ratio, max_drawdown, win_rate, tail_risk_ratio],
            dtype=np.float64,
        )

    def optimize(
        self,
        sharpe_ratio: float,
        max_drawdown: float,
        win_rate: float,
        tail_risk_ratio: float,
    ) -> Optional[Dict[str, float]]:
        self._logger.info(
            "rl_optimization.started",
            sharpe_ratio=sharpe_ratio,
            max_drawdown=max_drawdown,
            win_rate=win_rate,
            tail_risk_ratio=tail_risk_ratio,
        )

        try:
            obs = self._build_observation(sharpe_ratio, max_drawdown, win_rate, tail_risk_ratio)
            self._env.inject_observation(obs)

            self._model = PPO(
                "MlpPolicy",
                self._env,
                verbose=0,
                device="auto",
                **self._ppo_config,
            )
            self._model.learn(total_timesteps=self._total_timesteps)

            raw_action, _ = self._model.predict(obs, deterministic=True)

        except MemoryError:
            self._logger.error("rl_optimization.memory_error", message="GPU/CPU内存不足，终止本次优化保留旧参数")
            return None
        except RuntimeError as exc:
            if "out of memory" in str(exc).lower() or "CUDA" in str(exc):
                self._logger.error("rl_optimization.gpu_memory_error", message="GPU内存不足，终止本次优化保留旧参数")
                return None
            self._logger.error("rl_optimization.runtime_error", message=str(exc))
            return None
        except Exception as exc:
            self._logger.error("rl_optimization.unexpected_error", message=str(exc))
            return None

        rl_params = self._action_to_params(raw_action)

        pre_moat_params = dict(rl_params)
        rl_params = self._moat.enforce(rl_params)

        all_truncated = self._check_all_truncated(pre_moat_params, rl_params)
        if all_truncated:
            self._logger.warning(
                "rl_optimization.all_truncated",
                message="RL输出参数全部被护城河截断，不执行软更新",
            )
            return None

        updated_params = self._ema_updater.update(
            old_params=self._current_params,
            new_params=rl_params,
        )

        updated_params = self._moat.enforce(updated_params)
        self._current_params = dict(updated_params)

        self._last_optimization_time = time.time()
        self._optimization_count += 1

        self._logger.info(
            "rl_optimization.completed",
            optimization_count=self._optimization_count,
            updated_params=updated_params,
        )

        return updated_params

    def _action_to_params(self, action: np.ndarray) -> Dict[str, float]:
        hmm_smoothing_delta = float(action[0]) * 0.1
        kama_efficiency_delta = float(action[1]) * 0.1
        iv_delta_slope_delta = float(action[2]) * 0.001

        result = dict(self._current_params)
        result["hmm_smoothing_coefficient"] = result.get("hmm_smoothing_coefficient", 0.662698) + hmm_smoothing_delta
        result["kama_efficiency_sensitivity"] = result.get("kama_efficiency_sensitivity", 0.480139) + kama_efficiency_delta
        result["iv_delta_slope"] = result.get("iv_delta_slope", 0.000362) + iv_delta_slope_delta
        return result

    def _check_all_truncated(
        self,
        pre_moat: Dict[str, float],
        post_moat: Dict[str, float],
    ) -> bool:
        moated_keys = [k for k in pre_moat if self._moat.is_moated_key(k)]
        if not moated_keys:
            return False
        for key in moated_keys:
            if key in post_moat and key in pre_moat:
                if abs(float(pre_moat[key]) - float(post_moat[key])) > 1e-12:
                    continue
                else:
                    return False
            else:
                return False
        return True

    def get_current_params(self) -> Dict[str, float]:
        return dict(self._current_params)

    def set_current_params(self, params: Dict[str, float]) -> None:
        self._current_params = self._moat.enforce(dict(params))

    def get_optimization_count(self) -> int:
        return self._optimization_count

    def get_last_optimization_time(self) -> float:
        return self._last_optimization_time