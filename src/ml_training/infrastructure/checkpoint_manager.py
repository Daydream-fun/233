import os
import time
from typing import Any, Dict, Optional

from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)


class CheckpointManager:
    def __init__(self, checkpoint_dir: str = "./data/checkpoints"):
        self._checkpoint_dir = checkpoint_dir
        os.makedirs(checkpoint_dir, exist_ok=True)

    def save_checkpoint(self, model_name: str, state: Dict[str, Any], step: int) -> str:
        ts = int(time.time())
        filename = f"{model_name}_step{step}_ts{ts}.ckpt"
        filepath = os.path.join(self._checkpoint_dir, filename)
        import pickle
        with open(filepath, "wb") as f:
            pickle.dump({"model_name": model_name, "step": step, "timestamp": ts, "state": state}, f)
        logger.info("checkpoint_saved", model_name=model_name, step=step, filepath=filepath)
        return filepath

    def load_latest_checkpoint(self, model_name: str) -> Optional[Dict[str, Any]]:
        checkpoints = []
        for fname in os.listdir(self._checkpoint_dir):
            if fname.startswith(model_name) and fname.endswith(".ckpt"):
                checkpoints.append(fname)
        if not checkpoints:
            return None
        checkpoints.sort(reverse=True)
        latest = os.path.join(self._checkpoint_dir, checkpoints[0])
        import pickle
        with open(latest, "rb") as f:
            data = pickle.load(f)
        logger.info("checkpoint_loaded", model_name=model_name, filepath=latest, step=data.get("step"))
        return data