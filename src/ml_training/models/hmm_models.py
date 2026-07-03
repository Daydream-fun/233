import warnings
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


@dataclass(frozen=True)
class TrainingMetadata:
    train_timestamp: float = 0.0
    data_range_start: str = ""
    data_range_end: str = ""
    n_restarts: int = 20
    best_log_likelihood: float = 0.0
    converged: bool = False
    n_data_points: int = 0


@dataclass(frozen=True)
class HMMModelParams:
    transmat: Tuple[Tuple[float, ...], ...] = ((0.25, 0.25, 0.25, 0.25),) * 4
    means: Tuple[Tuple[float, ...], ...] = ((0.0,) * 4,) * 4
    covars: Tuple[Tuple[Tuple[float, ...], ...], ...] = (((1.0,) * 4,) * 4,) * 4
    startprob: Tuple[float, ...] = (0.25, 0.25, 0.25, 0.25)
    n_components: int = 4

    def __post_init__(self):
        if self.n_components != 4:
            raise AssertionError(f"n_components must be 4, got {self.n_components}")
        for i, row in enumerate(self.transmat):
            row_sum = sum(row)
            if abs(row_sum - 1.0) >= 1e-3:
                raise AssertionError(f"transmat row {i} sum={row_sum}, expected 1.0")
        sp_sum = sum(self.startprob)
        if abs(sp_sum - 1.0) >= 1e-3:
            raise AssertionError(f"startprob sum={sp_sum}, expected 1.0")


@dataclass(frozen=True)
class HMMModelArtifact:
    schema_version: str = "1.0"
    model_params: Optional[HMMModelParams] = None
    label_map: Dict[int, str] = field(default_factory=lambda: {0: "panic", 1: "bull_trend", 2: "chop", 3: "bubble"})
    feature_names: List[str] = field(default_factory=list)
    training_metadata: Optional[TrainingMetadata] = None
    label_confidence: Dict[int, float] = field(default_factory=dict)


@dataclass(frozen=True)
class RestartResult:
    seed: int = 0
    converged: bool = False
    log_likelihood: float = -np.inf
    model_params: Optional[Dict[str, Any]] = None
    label_map: Optional[Dict[int, str]] = None


@dataclass(frozen=True)
class LabelSwitchingReport:
    n_restarts: int = 0
    n_converged: int = 0
    label_consistency_score: float = 0.0
    detected_switches: Tuple[Tuple[int, int, str], ...] = ()
    best_restart_idx: int = 0
    all_log_likelihoods: Tuple[float, ...] = ()