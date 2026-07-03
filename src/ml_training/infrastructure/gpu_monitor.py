from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)

_GPU_MEMORY_WARN_GB = 7.0


def check_gpu_available() -> bool:
    try:
        import torch
        available = torch.cuda.is_available()
        if not available:
            logger.error("gpu_not_available", message="GPU not available, PPO training requires GPU")
        return available
    except ImportError:
        logger.error("torch_not_installed", message="PyTorch not installed")
        return False


def get_gpu_memory_usage_gb() -> float:
    try:
        import torch
        if not torch.cuda.is_available():
            return 0.0
        return torch.cuda.memory_allocated() / (1024 ** 3)
    except ImportError:
        return 0.0


def check_gpu_memory() -> bool:
    usage = get_gpu_memory_usage_gb()
    if usage > _GPU_MEMORY_WARN_GB:
        logger.warn("gpu_memory_high", usage_gb=usage, threshold_gb=_GPU_MEMORY_WARN_GB)
        return False
    return True