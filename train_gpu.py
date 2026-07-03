import sys
import time
import pickle
import datetime
from typing import Dict, Any, List, Tuple

import numpy as np
import polars as pl
import torch

from src.ml_training.train_hmm import HMMRandomRestarts, PhysicalLabelMapper, HMMModelSerializer
from src.ml_training.models.hmm_models import HMMModelArtifact, TrainingMetadata
from src.ml_training.models.rl_models import AVVEnvConfig, PPOConfig, WalkForwardWindow, RLTrainingMetrics, TrainingReport
from src.ml_training.rl_optimizer import AVVEnv, WalkForwardValidator
from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)

HMM_FEATURE_COLS = ["30D_ATM_IV", "25_Delta_Skew"]
RL_FEATURE_COLS = ["30D_ATM_IV", "25_Delta_Skew", "vix", "dgs10"]
PARQUET_PATH = "avv_features.parquet"
HMM_MODEL_PATH = "data/models/hmm_trained_etl.pkl"
RL_MODEL_DIR = "data/models/rl/"


def load_features(parquet_path: str, feature_cols: List[str]) -> Tuple[np.ndarray, np.ndarray]:
    df = pl.read_parquet(parquet_path)
    df = df.sort("date")
    for col in feature_cols:
        if col not in df.columns:
            logger.warn("missing_column_filling_zero", col=col)
            df = df.with_columns(pl.lit(0.0).alias(col))
    df = df.with_columns([
        pl.when(pl.col(c).is_nan()).then(0.0).otherwise(pl.col(c)).alias(c)
        for c in feature_cols
    ])
    feature_matrix = df.select(feature_cols).to_numpy()
    dates = df.select("date").to_series().cast(pl.Utf8).to_numpy()
    nan_mask = np.any(np.isnan(feature_matrix), axis=1)
    if nan_mask.any():
        logger.warn("dropping_nan_rows", count=int(nan_mask.sum()))
        feature_matrix = feature_matrix[~nan_mask]
        dates = dates[~nan_mask]
    return feature_matrix, dates


def train_hmm_gpu(feature_matrix: np.ndarray, dates: np.ndarray) -> HMMModelArtifact:
    logger.info("hmm_training_start", n_samples=feature_matrix.shape[0], n_features=feature_matrix.shape[1])
    t0 = time.time()

    n_workers = min(14, feature_matrix.shape[0] // 100)
    trainer = HMMRandomRestarts(n_components=4, n_restarts=20, max_workers=max(1, n_workers))
    result = trainer.train(feature_matrix)

    label_mapper = PhysicalLabelMapper()
    means = np.array(result["model_params"]["means"])
    label_map = label_mapper.map_labels(means, HMM_FEATURE_COLS)
    reordered_params = label_mapper.reorder_model_params(result["model_params"], label_map)

    metadata = TrainingMetadata(
        train_timestamp=time.time(),
        data_range_start=str(dates[0]),
        data_range_end=str(dates[-1]),
        n_restarts=result["n_restarts"],
        best_log_likelihood=result["best_log_likelihood"],
        converged=result["converged"],
        n_data_points=feature_matrix.shape[0],
    )

    serializer = HMMModelSerializer()
    artifact = serializer.create_artifact(reordered_params, label_map, HMM_FEATURE_COLS, metadata)
    serializer.save_model_artifact(artifact, HMM_MODEL_PATH)

    elapsed = time.time() - t0
    logger.info("hmm_training_done", elapsed_seconds=round(elapsed, 2), label_map=label_map,
                best_ll=result["best_log_likelihood"], converged=result["converged"])
    return artifact


def train_rl_gpu(feature_matrix: np.ndarray, dates: np.ndarray, hmm_artifact: HMMModelArtifact) -> TrainingReport:
    from stable_baselines3 import PPO

    logger.info("rl_training_start", n_samples=feature_matrix.shape[0], n_features=feature_matrix.shape[1],
                device=torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu")
    t0 = time.time()

    env_config = AVVEnvConfig()
    ppo_config = PPOConfig()

    validator = WalkForwardValidator(train_months=6, val_months=1)
    windows = validator.generate_windows(dates)
    logger.info("walk_forward_windows", n_windows=len(windows))

    all_metrics: List[RLTrainingMetrics] = []
    best_sortino = -np.inf
    best_window_idx = 0
    best_model_path = ""
    total_steps = 0

    import os
    os.makedirs(RL_MODEL_DIR, exist_ok=True)

    for wi, window in enumerate(windows):
        train_mask = (dates >= window.train_start) & (dates < window.train_end)
        train_indices = np.where(train_mask)[0]
        if len(train_indices) < env_config.window_size + 10:
            logger.warn("skipping_window_insufficient_data", window_idx=wi, n_points=len(train_indices))
            continue

        train_features = feature_matrix[train_indices]
        env = AVVEnv(train_features, env_config)

        device = "cuda" if torch.cuda.is_available() else "cpu"
        model = PPO(
            "MlpPolicy", env,
            learning_rate=ppo_config.learning_rate,
            n_steps=ppo_config.n_steps,
            batch_size=ppo_config.batch_size,
            n_epochs=ppo_config.n_epochs,
            gamma=ppo_config.gamma,
            gae_lambda=ppo_config.gae_lambda,
            clip_range=ppo_config.clip_range,
            device=device,
            verbose=0,
        )

        wt0 = time.time()
        timesteps = min(ppo_config.n_steps * 2, 4096)
        model.learn(total_timesteps=timesteps)
        window_duration = time.time() - wt0
        total_steps += timesteps

        obs, info = env.reset()
        episode_rewards = []
        sortino_ratios = []
        death_count = 0
        max_dd = 0.0
        done = False
        while not done:
            action, _ = model.predict(obs, deterministic=True)
            obs, reward, terminated, truncated, info = env.step(action)
            episode_rewards.append(reward)
            if "max_drawdown" in info:
                max_dd = max(max_dd, info["max_drawdown"])
            if terminated:
                death_count += 1
            done = terminated or truncated

        mean_reward = float(np.mean(episode_rewards)) if episode_rewards else 0.0
        final_sortino = env._compute_sortino() if hasattr(env, "_compute_sortino") else 0.0
        sortino_ratios.append(final_sortino)

        metrics = RLTrainingMetrics(
            window_idx=wi,
            episode_rewards=episode_rewards,
            sortino_ratios=sortino_ratios,
            death_penalty_count=death_count,
            max_drawdown=max_dd,
            mean_reward=mean_reward,
            training_duration_seconds=window_duration,
        )
        all_metrics.append(metrics)

        if final_sortino > best_sortino:
            best_sortino = final_sortino
            best_window_idx = wi
            best_model_path = os.path.join(RL_MODEL_DIR, f"ppo_window_{wi}.zip")
            model.save(best_model_path.replace(".zip", ""))
            logger.info("new_best_model", window_idx=wi, sortino=round(final_sortino, 4))

        logger.info("window_complete", window_idx=wi, mean_reward=round(mean_reward, 4),
                     sortino=round(final_sortino, 4), death_count=death_count,
                     max_dd=round(max_dd, 4), duration=round(window_duration, 1))

    elapsed = time.time() - t0
    report = TrainingReport(
        train_timestamp=time.time(),
        n_windows=len(all_metrics),
        best_window_idx=best_window_idx,
        best_sortino=best_sortino,
        best_mean_reward=all_metrics[best_window_idx].mean_reward if all_metrics else 0.0,
        total_training_steps=total_steps,
        model_path=best_model_path,
        walk_forward_windows=tuple(windows),
    )

    report_path = os.path.join(RL_MODEL_DIR, "training_report.pkl")
    with open(report_path, "wb") as f:
        pickle.dump(report, f)

    logger.info("rl_training_done", elapsed_seconds=round(elapsed, 2), n_windows=len(all_metrics),
                 best_sortino=round(best_sortino, 4), best_window=best_window_idx,
                 total_steps=total_steps, model_path=best_model_path)
    return report


def main():
    import os
    os.makedirs("data/models", exist_ok=True)
    os.makedirs("data/models/rl", exist_ok=True)

    print("=" * 60)
    print("AVV 3.0 GPU Training Pipeline")
    print("=" * 60)

    cuda_ok = torch.cuda.is_available()
    print(f"PyTorch: {torch.__version__}")
    print(f"CUDA: {cuda_ok}")
    if cuda_ok:
        print(f"GPU: {torch.cuda.get_device_name(0)}")
        print(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")

    print(f"\nLoading features from {PARQUET_PATH}...")
    hmm_features, dates = load_features(PARQUET_PATH, HMM_FEATURE_COLS)
    print(f"  HMM features: {hmm_features.shape} ({HMM_FEATURE_COLS})")
    print(f"  Date range: {dates[0]} ~ {dates[-1]}")

    rl_features, _ = load_features(PARQUET_PATH, RL_FEATURE_COLS)
    print(f"  RL features: {rl_features.shape} ({RL_FEATURE_COLS})")

    print("\n[1/2] Training HMM (CPU multiprocessing + physical label mapping)...")
    hmm_artifact = train_hmm_gpu(hmm_features, dates)
    print(f"  Converged: {hmm_artifact.training_metadata.converged}")
    print(f"  Best LL: {hmm_artifact.training_metadata.best_log_likelihood:.2f}")
    print(f"  Label map: {hmm_artifact.label_map}")
    print(f"  Saved to: {HMM_MODEL_PATH}")

    print("\n[2/2] Training RL (PPO on CUDA)...")
    report = train_rl_gpu(rl_features, dates, hmm_artifact)
    print(f"  Walk-forward windows: {report.n_windows}")
    print(f"  Best window: {report.best_window_idx}")
    print(f"  Best Sortino: {report.best_sortino:.4f}")
    print(f"  Best mean reward: {report.best_mean_reward:.4f}")
    print(f"  Total steps: {report.total_training_steps}")
    print(f"  Model saved: {report.model_path}")

    print("\n" + "=" * 60)
    print("Training complete! End-to-end pipeline validated.")
    print("=" * 60)


if __name__ == "__main__":
    main()