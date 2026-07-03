import copy
import json
import os
from typing import Any, Dict, List

import structlog

_DEFAULT_MOAT: Dict[str, float] = {
    "max_margin_ratio": 0.15,
    "max_delta_abs": 0.30,
    "profit_take_threshold": 0.50,
    "force_roll_dte": 21,
    "doom_put_delta_max": 0.02,
    "doom_put_min_dte": 180,
    "soft_update_tau": 0.1,
}

PARAMETER_MOAT: Dict[str, float] = dict(_DEFAULT_MOAT)

_RL_PARAMS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "config", "rl_params.json")

def _load_moat_from_config() -> None:
    global PARAMETER_MOAT
    try:
        if os.path.exists(_RL_PARAMS_PATH):
            with open(_RL_PARAMS_PATH, "r") as f:
                rl_data = json.load(f)
            for key in _DEFAULT_MOAT:
                if key in rl_data:
                    PARAMETER_MOAT[key] = rl_data[key]
    except Exception:
        pass

_load_moat_from_config()

_INTEGER_KEYS = {"force_roll_dte", "doom_put_min_dte"}

_ABSOLUTE_KEYS = {"max_delta_abs", "target_delta"}


class ParameterMoat:

    def __init__(self) -> None:
        self._logger = structlog.get_logger("parameter_moat")
        self._truncation_log: List[Dict[str, Any]] = []

    def enforce(self, params: Dict[str, Any]) -> Dict[str, Any]:
        result = copy.deepcopy(params)
        truncated_keys: List[str] = []

        for key, hard_limit in PARAMETER_MOAT.items():
            if key in result:
                original = result[key]
                if key in _INTEGER_KEYS:
                    if int(original) > int(hard_limit):
                        result[key] = int(hard_limit)
                        truncated_keys.append(key)
                else:
                    if float(original) > float(hard_limit):
                        result[key] = float(hard_limit)
                        truncated_keys.append(key)

        if "target_delta" in result:
            original = result["target_delta"]
            clamped = min(abs(float(original)), PARAMETER_MOAT["max_delta_abs"])
            if abs(float(original)) > PARAMETER_MOAT["max_delta_abs"]:
                result["target_delta"] = clamped
                if "target_delta" not in truncated_keys:
                    truncated_keys.append("target_delta")

        for key in truncated_keys:
            self._logger.warning(
                "参数护城河截断",
                key=key,
                original_value=params.get(key),
                truncated_value=result.get(key),
                hard_limit=PARAMETER_MOAT.get(key, PARAMETER_MOAT.get("max_delta_abs")),
            )
            self._truncation_log.append({
                "key": key,
                "original": params.get(key),
                "truncated": result.get(key),
            })

        return result

    def is_moated_key(self, key: str) -> bool:
        return key in PARAMETER_MOAT or key in _ABSOLUTE_KEYS

    def get_hard_limit(self, key: str) -> float | None:
        return PARAMETER_MOAT.get(key)

    def get_truncation_log(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self._truncation_log)

    def clear_truncation_log(self) -> None:
        self._truncation_log.clear()

    def validate_all(self, params: Dict[str, Any]) -> bool:
        for key, hard_limit in PARAMETER_MOAT.items():
            if key in params:
                val = params[key]
                if key in _INTEGER_KEYS:
                    if int(val) > int(hard_limit):
                        return False
                else:
                    if float(val) > float(hard_limit):
                        return False
        if "target_delta" in params:
            if abs(float(params["target_delta"])) > PARAMETER_MOAT["max_delta_abs"]:
                return False
        return True