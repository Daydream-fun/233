from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Tuple

from src.ml_training.models.hmm_models import HMMModelArtifact


@dataclass(frozen=True)
class AVVEnvConfig:
    window_size: int = 126
    taker_fee_multiplier: float = 2.0
    slippage_ticks: Tuple[int, int] = (2, 3)
    extreme_iv_percentile: float = 90.0
    death_penalty_threshold: float = 0.08
    death_penalty_reward: float = -100.0
    max_margin_ratio: float = 0.15
    sortino_target_return: float = 0.0
    walk_forward_train_months: int = 6
    walk_forward_val_months: int = 1
    initial_capital: float = 100000.0


class ValidationMode(str, Enum):
    ROLLING = "rolling"
    EXPANDING = "expanding"
    PURGED_KFOLD = "purged_kfold"


@dataclass(frozen=True)
class WalkForwardWindow:
    train_start: str = ""
    train_end: str = ""
    val_start: str = ""
    val_end: str = ""
    embargo_days: int = 0

    def __post_init__(self):
        assert self.val_start >= self.train_end, "Validation must start after training ends"


@dataclass(frozen=True)
class PPOConfig:
    learning_rate: float = 3e-4
    n_steps: int = 2048
    batch_size: int = 64
    n_epochs: int = 10
    gamma: float = 0.99
    gae_lambda: float = 0.95
    clip_range: float = 0.2
    device: str = "cuda"


@dataclass
class RLTrainingMetrics:
    window_idx: int = 0
    episode_rewards: List[float] = field(default_factory=list)
    sortino_ratios: List[float] = field(default_factory=list)
    death_penalty_count: int = 0
    max_drawdown: float = 0.0
    mean_reward: float = 0.0
    training_duration_seconds: float = 0.0


@dataclass(frozen=True)
class TrainingReport:
    train_timestamp: float = 0.0
    n_windows: int = 0
    best_window_idx: int = 0
    best_sortino: float = 0.0
    best_mean_reward: float = 0.0
    total_training_steps: int = 0
    model_path: str = ""
    walk_forward_windows: Tuple[WalkForwardWindow, ...] = ()


@dataclass(frozen=True)
class PurgedKFoldConfig:
    n_splits: int = 5
    embargo_days: int = 5
    min_train_days: int = 180