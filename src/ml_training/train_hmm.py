import time
import pickle
from typing import Dict, Any, List, Optional, Tuple
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from hmmlearn.hmm import GaussianHMM

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.hmm_models import HMMModelParams, HMMModelArtifact, TrainingMetadata, RestartResult, LabelSwitchingReport
from src.ml_training.label_switching_detector import LabelSwitchingDetector

logger = setup_logger(__name__)

_N_RESTARTS = 20
_MAX_ITER = 500
_TOL = 1e-6
_SEED_BASE = 42
_SEED_STEP = 7
_MIN_DATA_POINTS = 365


def _train_single_hmm(args: Tuple) -> Dict[str, Any]:
    data, n_components, max_iter, tol, seed = args
    try:
        model = GaussianHMM(n_components=n_components, covariance_type="full", n_iter=max_iter, tol=tol, random_state=seed)
        model.fit(data)
        return {"converged": True, "log_likelihood": model.score(data), "model_params": {
            "transmat": model.transmat_.tolist(), "means": model.means_.tolist(),
            "covars": model.covars_.tolist(), "startprob": model.startprob_.tolist(),
        }, "seed": seed}
    except Exception as e:
        return {"converged": False, "log_likelihood": -np.inf, "model_params": None, "seed": seed, "error": str(e)}


class HMMRandomRestarts:
    def __init__(self, n_components: int = 4, n_restarts: int = _N_RESTARTS, max_iter: int = _MAX_ITER, tol: float = _TOL, max_workers: int = 14):
        self._n_components = n_components
        self._n_restarts = n_restarts
        self._max_iter = max_iter
        self._tol = tol
        self._max_workers = max_workers

    def train(self, data: np.ndarray) -> Dict[str, Any]:
        if len(data) < _MIN_DATA_POINTS:
            raise ValueError(f"Insufficient data: {len(data)} rows, minimum {_MIN_DATA_POINTS} required")

        args_list = [(data, self._n_components, self._max_iter, self._tol, _SEED_BASE + i * _SEED_STEP) for i in range(self._n_restarts)]

        if self._max_workers > 1:
            with ProcessPoolExecutor(max_workers=min(self._max_workers, self._n_restarts)) as executor:
                results = list(executor.map(_train_single_hmm, args_list))
        else:
            results = [_train_single_hmm(a) for a in args_list]

        best = max(results, key=lambda r: r["log_likelihood"])
        any_converged = any(r["converged"] for r in results)
        logger.info("hmm_training_complete", n_restarts=self._n_restarts, best_ll=best["log_likelihood"], any_converged=any_converged)

        all_results = []
        for r in results:
            label_map = None
            if r["converged"] and r["model_params"] is not None:
                try:
                    means_arr = np.array(r["model_params"]["means"])
                    label_map = PhysicalLabelMapper().map_labels(means_arr, None)
                except Exception:
                    pass
            all_results.append(RestartResult(
                seed=r.get("seed", 0),
                converged=r["converged"],
                log_likelihood=r["log_likelihood"],
                model_params=r.get("model_params"),
                label_map=label_map,
            ))

        label_switching_report = LabelSwitchingDetector().detect(all_results, self._n_components)

        return {
            "model_params": best["model_params"],
            "best_log_likelihood": best["log_likelihood"],
            "converged": best["converged"],
            "n_restarts": self._n_restarts,
            "any_converged": any_converged,
            "all_results": all_results,
            "label_switching_report": label_switching_report,
        }


class PhysicalLabelMapper:
    LABEL_ORDER_BY_IV_MVRV = {
        "panic": (1, 0),
        "bull_trend": (0, 1),
        "chop": (0, 0),
        "bubble": (1, 1),
    }

    def map_labels_with_confidence(self, means: np.ndarray, feature_names: Optional[List[str]] = None) -> Dict[int, Tuple[str, float]]:
        n_states = means.shape[0]
        iv_col = 0
        mvrv_col = min(1, means.shape[1] - 1) if means.shape[1] > 1 else 0

        iv_means = means[:, iv_col]
        mvrv_means = means[:, mvrv_col]
        iv_median = np.median(iv_means)
        mvrv_median = np.median(mvrv_means)

        label_map = {}
        confidence = {}
        for i in range(n_states):
            high_iv = iv_means[i] >= iv_median
            high_mvrv = mvrv_means[i] >= mvrv_median
            if high_iv and not high_mvrv:
                label_map[i] = "panic"
            elif not high_iv and high_mvrv:
                label_map[i] = "bull_trend"
            elif not high_iv and not high_mvrv:
                label_map[i] = "chop"
            else:
                label_map[i] = "bubble"

            iv_dist = abs(iv_means[i] - iv_median) / (abs(iv_median) + 1e-10)
            mvrv_dist = abs(mvrv_means[i] - mvrv_median) / (abs(mvrv_median) + 1e-10)
            confidence[i] = min(1.0, (iv_dist + mvrv_dist) / 2.0 + 0.5)

        label_counts: Dict[str, int] = {}
        for lbl in label_map.values():
            label_counts[lbl] = label_counts.get(lbl, 0) + 1
        for i, lbl in label_map.items():
            if label_counts[lbl] > 1:
                confidence[i] *= 1.0 / label_counts[lbl]

        return {i: (label_map[i], confidence[i]) for i in range(n_states)}

    def map_labels(self, means: np.ndarray, feature_names: Optional[List[str]] = None) -> Dict[int, str]:
        with_conf = self.map_labels_with_confidence(means, feature_names)
        result = {i: lbl for i, (lbl, _) in with_conf.items()}

        n_states = means.shape[0]
        if len(set(result.values())) < n_states:
            logger.warn("label_mapping_low_confidence", label_map=result)

        return result

    def reorder_model_params(self, model_params: Dict[str, Any], label_map: Dict[int, str]) -> Dict[str, Any]:
        desired_order = ["panic", "bull_trend", "chop", "bubble"]
        current_to_desired = {}
        for state_idx, label in label_map.items():
            desired_idx = desired_order.index(label)
            current_to_desired[state_idx] = desired_idx

        reorder = [0] * len(label_map)
        for src, dst in current_to_desired.items():
            reorder[dst] = src

        means_arr = np.array(model_params["means"])
        transmat_arr = np.array(model_params["transmat"])
        covars_arr = np.array(model_params["covars"])
        startprob_arr = np.array(model_params["startprob"])

        reordered = {
            "means": means_arr[reorder].tolist(),
            "transmat": transmat_arr[reorder][:, reorder].tolist(),
            "covars": covars_arr[reorder].tolist(),
            "startprob": startprob_arr[reorder].tolist(),
        }
        return reordered


class HMMModelSerializer:
    def save_model_artifact(self, artifact: HMMModelArtifact, path: str) -> None:
        with open(path, "wb") as f:
            pickle.dump(artifact, f)
        logger.info("hmm_model_saved", path=path)

    def load_model_artifact(self, path: str) -> HMMModelArtifact:
        with open(path, "rb") as f:
            artifact = pickle.load(f)
        return artifact

    def create_artifact(self, model_params: Dict[str, Any], label_map: Dict[int, str], feature_names: List[str], training_metadata: TrainingMetadata, label_confidence: Optional[Dict[int, float]] = None) -> HMMModelArtifact:
        transmat_arr = np.array(model_params["transmat"])
        transmat_arr = transmat_arr / transmat_arr.sum(axis=1, keepdims=True)
        startprob_arr = np.array(model_params["startprob"])
        startprob_arr = startprob_arr / startprob_arr.sum()
        params = HMMModelParams(
            transmat=tuple(tuple(row) for row in transmat_arr.tolist()),
            means=tuple(tuple(row) for row in model_params["means"]),
            covars=tuple(tuple(tuple(c) for c in cov) for cov in model_params["covars"]),
            startprob=tuple(startprob_arr.tolist()),
            n_components=4,
        )
        return HMMModelArtifact(
            schema_version="1.0",
            model_params=params,
            label_map=label_map,
            feature_names=feature_names,
            training_metadata=training_metadata,
            label_confidence=label_confidence or {},
        )