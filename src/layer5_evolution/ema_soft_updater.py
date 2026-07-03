import copy
import time
from typing import Any, Dict, List, Optional

import structlog

from src.models.rl_params import RLUpdateRecord
from src.layer5_evolution.parameter_moat import ParameterMoat


class EMASoftUpdater:

    def __init__(self, tau: float = 0.1) -> None:
        self._tau = tau
        self._logger = structlog.get_logger("ema_soft_updater")
        self._moat = ParameterMoat()
        self._update_history: List[RLUpdateRecord] = []
        self._current_learning_rate: float = 0.0
        self._current_epsilon: float = 0.0

    @property
    def tau(self) -> float:
        return self._tau

    def update(
        self,
        old_params: Dict[str, float],
        new_params: Dict[str, float],
    ) -> Dict[str, float]:
        result: Dict[str, Any] = copy.deepcopy(old_params)
        truncated_records: List[Dict[str, Any]] = []

        for key, new_val in new_params.items():
            if key not in old_params:
                result[key] = new_val
                continue

            old_val = old_params[key]
            try:
                blended = self._tau * float(new_val) + (1.0 - self._tau) * float(old_val)
                result[key] = blended
            except (TypeError, ValueError):
                result[key] = old_val
                self._logger.warning(
                    "ema_soft_updater.type_error",
                    key=key,
                    old_val=old_val,
                    new_val=new_val,
                )

        pre_moat = dict(result)
        result = self._moat.enforce(result)

        for key in result:
            if key in pre_moat and abs(float(pre_moat.get(key, 0)) - float(result.get(key, 0))) > 1e-12:
                truncated_records.append({
                    "key": key,
                    "pre_moat": pre_moat[key],
                    "post_moat": result[key],
                })

        record = RLUpdateRecord(
            schema_version="1.0",
            timestamp=time.time(),
            loss=self._compute_avg_loss(),
            gradient_norm=self._compute_avg_gradient_norm(),
            learning_rate=self._current_learning_rate,
            epsilon=self._current_epsilon,
            episodes_seen=len(self._update_history),
        )
        self._update_history.append(record)

        self._logger.info(
            "ema_soft_updater.updated",
            tau=self._tau,
            keys_updated=list(new_params.keys()),
            truncated_keys=[r["key"] for r in truncated_records],
        )

        return result

    def compute_blended(self, old_val: float, new_val: float) -> float:
        return self._tau * new_val + (1.0 - self._tau) * old_val

    def get_update_history(self) -> List[RLUpdateRecord]:
        return list(self._update_history)

    def clear_history(self) -> None:
        self._update_history.clear()

    def set_training_metrics(self, learning_rate: float = 0.0, epsilon: float = 0.0) -> None:
        self._current_learning_rate = learning_rate
        self._current_epsilon = epsilon

    def _compute_avg_loss(self) -> float:
        if not self._update_history:
            return 0.0
        recent = self._update_history[-10:]
        return sum(r.loss for r in recent) / len(recent)

    def _compute_avg_gradient_norm(self) -> float:
        if not self._update_history:
            return 0.0
        recent = self._update_history[-10:]
        return sum(r.gradient_norm for r in recent) / len(recent)