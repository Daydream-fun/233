from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from hmmlearn.hmm import GaussianHMM


def _load_historical_data(data_dir: str) -> pd.DataFrame:
    data_path = Path(data_dir)
    frames = []
    for parquet_file in sorted(data_path.glob("*.parquet")):
        try:
            df = pd.read_parquet(parquet_file, engine="pyarrow")
            frames.append(df)
        except Exception as exc:
            print(f"warning: failed to load {parquet_file}: {exc}", file=sys.stderr)
    if not frames:
        csv_files = sorted(data_path.glob("*.csv"))
        for csv_file in csv_files:
            try:
                df = pd.read_csv(csv_file)
                frames.append(df)
            except Exception as exc:
                print(f"warning: failed to load {csv_file}: {exc}", file=sys.stderr)
    if not frames:
        print(f"error: no data files found in {data_dir}", file=sys.stderr)
        sys.exit(1)
    combined = pd.concat(frames, ignore_index=True)
    combined = combined.sort_values("timestamp" if "timestamp" in combined.columns else combined.columns[0])
    combined = combined.reset_index(drop=True)
    return combined


def _extract_observations(df: pd.DataFrame) -> np.ndarray:
    feature_cols = []
    for col in ["returns", "volatility", "volume_ratio", "funding_rate"]:
        if col in df.columns:
            feature_cols.append(col)
    if not feature_cols:
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        exclude = {"timestamp", "id", "index"}
        feature_cols = [c for c in numeric_cols if c not in exclude][:4]
    if not feature_cols:
        print("error: no numeric feature columns found", file=sys.stderr)
        sys.exit(1)
    print(f"using features: {feature_cols}")
    observations = df[feature_cols].values.astype(np.float64)
    means = np.nanmean(observations, axis=0)
    for col_idx in range(observations.shape[1]):
        mask = np.isnan(observations[:, col_idx])
        observations[mask, col_idx] = means[col_idx] if not np.isnan(means[col_idx]) else 0.0
    return observations


def _train_hmm(observations: np.ndarray, n_components: int, max_iter: int) -> GaussianHMM:
    model = GaussianHMM(
        n_components=n_components,
        covariance_type="full",
        n_iter=max_iter,
        tol=1e-6,
        random_state=42,
    )
    model.fit(observations)
    return model


def _save_model(model: GaussianHMM, output_path: str) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    import pickle
    with open(output, "wb") as f:
        pickle.dump(model, f)
    converged = model.monitor_.converged
    iterations = model.monitor_.iter
    print(f"model saved to {output}")
    print(f"converged: {converged}, iterations: {iterations}")
    print(f"n_components: {model.n_components}")
    if hasattr(model, "transmat_"):
        print(f"transition matrix:\n{model.transmat_}")


def main() -> None:
    parser = argparse.ArgumentParser(description="AVV 2.0 HMM Offline Training")
    parser.add_argument("--data-dir", type=str, default="./data/historical", help="Directory containing historical data files")
    parser.add_argument("--output-path", type=str, default="./data/models/hmm_model.pkl", help="Output path for trained model")
    parser.add_argument("--n-components", type=int, default=4, help="Number of HMM hidden states")
    parser.add_argument("--max-iter", type=int, default=500, help="Maximum training iterations")
    args = parser.parse_args()

    print(f"loading data from {args.data_dir}")
    df = _load_historical_data(args.data_dir)
    print(f"loaded {len(df)} records")

    observations = _extract_observations(df)
    print(f"observation shape: {observations.shape}")

    min_samples = 365
    if len(observations) < min_samples:
        print(f"warning: only {len(observations)} samples, recommended >= {min_samples}", file=sys.stderr)

    print(f"training GaussianHMM with n_components={args.n_components}, max_iter={args.max_iter}")
    model = _train_hmm(observations, args.n_components, args.max_iter)
    _save_model(model, args.output_path)


if __name__ == "__main__":
    main()