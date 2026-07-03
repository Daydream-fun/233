import time

import pytest

from src.layer3_strategy.option_assembler import CandidateStructure
from src.layer3_strategy.sandbox_backtester import SandboxBacktester, SandboxCheckResult
from src.models.enums import OrderSide, StrategyType
from src.models.strategy_execution import OptionLeg


def _make_candidate(pnl_ratio=2.0, max_loss=5000.0, net_delta=-0.10, liquidity_score=0.999):
    short_leg = OptionLeg(
        symbol="BTC-USD-100000-P",
        option_type="put",
        side=OrderSide.SELL,
        strike=100000.0,
        expiry=time.time() + 30 * 86400,
        quantity=1.0,
        delta=-0.15,
        premium=2.5,
    )
    long_leg = OptionLeg(
        symbol="BTC-USD-95000-P",
        option_type="put",
        side=OrderSide.BUY,
        strike=95000.0,
        expiry=time.time() + 30 * 86400,
        quantity=1.0,
        delta=-0.05,
        premium=1.0,
    )
    return CandidateStructure(
        strategy_type=StrategyType.VERTICAL_SPREAD,
        legs=(short_leg, long_leg),
        net_delta=net_delta,
        net_gamma=0.0,
        net_theta=0.0,
        net_vega=0.0,
        theoretical_pnl_ratio=pnl_ratio,
        max_loss=max_loss,
        liquidity_score=liquidity_score,
        skew_efficiency=0.8,
        composite_score=0.75,
    )


class TestSandboxValidation:
    def test_pass_all_checks(self):
        sb = SandboxBacktester()
        candidate = _make_candidate(pnl_ratio=2.0, max_loss=5000.0, net_delta=-0.10, liquidity_score=0.999)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.passed is True
        assert result.pnl_ratio_ok is True
        assert result.max_loss_ok is True
        assert result.delta_ok is True
        assert result.liquidity_ok is True
        assert result.timeout_ok is True
        assert result.reason == "all_checks_passed"

    def test_fail_pnl_ratio(self):
        sb = SandboxBacktester()
        candidate = _make_candidate(pnl_ratio=1.0)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.passed is False
        assert result.pnl_ratio_ok is False
        assert "pnl_ratio" in result.reason

    def test_fail_max_loss(self):
        sb = SandboxBacktester()
        candidate = _make_candidate(max_loss=10000.0)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.passed is False
        assert result.max_loss_ok is False

    def test_fail_delta(self):
        sb = SandboxBacktester()
        candidate = _make_candidate(net_delta=0.50)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.passed is False
        assert result.delta_ok is False

    def test_fail_liquidity(self):
        sb = SandboxBacktester()
        candidate = _make_candidate(liquidity_score=0.001)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.passed is False
        assert result.liquidity_ok is False

    def test_zero_portfolio_value(self):
        sb = SandboxBacktester()
        candidate = _make_candidate()
        result = sb.validate(candidate, portfolio_value=0.0)
        assert result.passed is False
        assert result.max_loss_ok is False


class TestSandboxPnlRatio:
    def test_pnl_ratio_at_threshold(self):
        sb = SandboxBacktester(min_pnl_ratio=1.5)
        candidate = _make_candidate(pnl_ratio=1.5)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.pnl_ratio_ok is True

    def test_pnl_ratio_below_threshold(self):
        sb = SandboxBacktester(min_pnl_ratio=1.5)
        candidate = _make_candidate(pnl_ratio=1.49)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.pnl_ratio_ok is False


class TestSandboxMaxLoss:
    def test_max_loss_at_boundary(self):
        sb = SandboxBacktester(max_loss_pct=0.08)
        candidate = _make_candidate(max_loss=8000.0)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.max_loss_ok is True

    def test_max_loss_exceeds(self):
        sb = SandboxBacktester(max_loss_pct=0.08)
        candidate = _make_candidate(max_loss=9000.0)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.max_loss_ok is False


class TestSandboxDelta:
    def test_delta_at_boundary(self):
        sb = SandboxBacktester(max_net_delta=0.30)
        candidate = _make_candidate(net_delta=0.30)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.delta_ok is True

    def test_delta_exceeds(self):
        sb = SandboxBacktester(max_net_delta=0.30)
        candidate = _make_candidate(net_delta=0.31)
        result = sb.validate(candidate, portfolio_value=100000.0)
        assert result.delta_ok is False


class TestSandboxRun:
    def test_run_sandbox_pass(self):
        sb = SandboxBacktester()
        candidate = _make_candidate()
        report = sb.run_sandbox(candidate, portfolio_value=100000.0)
        assert report is not None
        assert report.strategy_type == StrategyType.VERTICAL_SPREAD

    def test_run_sandbox_fail(self):
        sb = SandboxBacktester()
        candidate = _make_candidate(pnl_ratio=0.5)
        report = sb.run_sandbox(candidate, portfolio_value=100000.0)
        assert report is None