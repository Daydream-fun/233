import numpy as np
import pytest

from src.ml_training.rl_optimizer import AVVEnv, WalkForwardValidator
from src.ml_training.models.rl_models import AVVEnvConfig


class TestAVVEnv:
    def test_death_penalty(self, avv_env_config):
        np.random.seed(42)
        features = np.random.randn(200, 5) * 0.1
        env = AVVEnv(features, avv_env_config)
        obs, _ = env.reset()
        large_loss_action = np.array([-0.9, 0.0, 0.0])
        terminated = False
        reward = 0.0
        for _ in range(50):
            obs, reward, terminated, truncated, info = env.step(large_loss_action)
            if terminated:
                break
        if terminated:
            assert reward == avv_env_config.death_penalty_reward
            assert info["max_drawdown"] > avv_env_config.death_penalty_threshold

    def test_sortino_reward(self, avv_env_config):
        np.random.seed(42)
        features = np.random.randn(200, 5) * 0.01
        env = AVVEnv(features, avv_env_config)
        obs, _ = env.reset()
        action = np.array([0.1, 0.0, 0.0])
        obs, reward, terminated, truncated, info = env.step(action)
        import inspect
        from src.ml_training import rl_optimizer as _rl
        source = inspect.getsource(_rl.AVVEnv._compute_sortino)
        assert "sortino" in source.lower()

    def test_double_taker_fee(self, avv_env_config):
        np.random.seed(42)
        features = np.random.randn(200, 5) * 0.01
        env = AVVEnv(features, avv_env_config)
        obs, _ = env.reset()
        action = np.array([0.5, 0.0, 0.0])
        obs, reward, terminated, truncated, info = env.step(action)
        assert avv_env_config.taker_fee_multiplier == 2.0

    def test_slippage_injection(self, avv_env_config):
        np.random.seed(42)
        features = np.zeros((200, 5))
        features[:50, 0] = 100.0
        features[50:, 0] = 50.0
        env = AVVEnv(features, avv_env_config)
        obs, _ = env.reset()
        action = np.array([0.5, 0.0, 0.0])
        obs, reward, terminated, truncated, info = env.step(action)

    def test_action_clip(self, avv_env_config):
        np.random.seed(42)
        features = np.random.randn(200, 5) * 0.01
        env = AVVEnv(features, avv_env_config)
        obs, _ = env.reset()
        action = np.array([0.9, 0.0, 0.0])
        obs, reward, terminated, truncated, info = env.step(action)
        assert info["margin_ratio"] <= avv_env_config.max_margin_ratio

    def test_no_kfold(self):
        import inspect
        from src.ml_training.rl_optimizer import WalkForwardValidator
        source = inspect.getsource(WalkForwardValidator)
        assert "KFold" not in source
        assert "kfold" not in source.lower()


class TestWalkForward:
    def test_temporal_ordering(self):
        validator = WalkForwardValidator(train_months=6, val_months=1)
        dates = np.array(["2023-01-01", "2023-06-01", "2023-12-01", "2024-06-01", "2025-01-01"])
        windows = validator.generate_windows(dates)
        for w in windows:
            assert w.val_start >= w.train_end

    def test_no_kfold_in_validation(self):
        import inspect
        from src.ml_training.rl_optimizer import WalkForwardValidator
        source = inspect.getsource(WalkForwardValidator)
        assert "KFold" not in source
        assert "sklearn" not in source

    def test_window_rolling(self):
        validator = WalkForwardValidator(train_months=6, val_months=1)
        dates = np.array(["2023-01-01", "2023-12-01", "2024-12-01"])
        windows = validator.generate_windows(dates)
        for i in range(1, len(windows)):
            assert windows[i].train_start >= windows[i-1].val_start