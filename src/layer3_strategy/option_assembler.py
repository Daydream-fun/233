import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import structlog

from src.models.enums import StrategyType, OrderSide
from src.models.strategy_execution import OptionLeg
from src.layer3_strategy.bs_pricer import BlackScholesPricer
from src.layer3_strategy.intent_generator import StrategyIntent

logger = structlog.get_logger(__name__)

_WEIGHT_PNL = 0.35
_WEIGHT_GREEKS = 0.25
_WEIGHT_LIQUIDITY = 0.20
_WEIGHT_SKEW = 0.20


@dataclass(frozen=True)
class CandidateStructure:
    strategy_type: StrategyType
    legs: Tuple[OptionLeg, ...]
    net_delta: float
    net_gamma: float
    net_theta: float
    net_vega: float
    theoretical_pnl_ratio: float
    max_loss: float
    liquidity_score: float
    skew_efficiency: float
    composite_score: float


class OptionStructureAssembler:

    def __init__(
        self,
        weight_pnl: float = _WEIGHT_PNL,
        weight_greeks: float = _WEIGHT_GREEKS,
        weight_liquidity: float = _WEIGHT_LIQUIDITY,
        weight_skew: float = _WEIGHT_SKEW,
    ):
        self._weight_pnl = weight_pnl
        self._weight_greeks = weight_greeks
        self._weight_liquidity = weight_liquidity
        self._weight_skew = weight_skew

    def assemble(
        self,
        intent: StrategyIntent,
        target_delta_range: Tuple[float, float],
        spread_width: float,
        spot: float,
        risk_free: float,
        skew: float,
        option_quotes: list,
    ) -> Optional[CandidateStructure]:
        candidates = []
        for stype in (StrategyType.VERTICAL_SPREAD, StrategyType.CALENDAR_SPREAD, StrategyType.RATIO_SPREAD):
            struct = self._build_structure(stype, intent, target_delta_range, spread_width, spot, risk_free, skew, option_quotes)
            if struct is not None:
                candidates.append(struct)
        if not candidates:
            logger.warning("no_candidate_structures_assembled", intent=intent.intent_name)
            return None
        best = max(candidates, key=lambda c: c.composite_score)
        logger.info("best_structure_selected", strategy_type=best.strategy_type.value, score=best.composite_score)
        return best

    def _build_structure(
        self,
        strategy_type: StrategyType,
        intent: StrategyIntent,
        target_delta_range: Tuple[float, float],
        spread_width: float,
        spot: float,
        risk_free: float,
        skew: float,
        option_quotes: list,
    ) -> Optional[CandidateStructure]:
        if strategy_type == StrategyType.VERTICAL_SPREAD:
            return self._build_vertical(intent, target_delta_range, spread_width, spot, risk_free, skew, option_quotes)
        elif strategy_type == StrategyType.CALENDAR_SPREAD:
            return self._build_calendar(intent, target_delta_range, spread_width, spot, risk_free, skew, option_quotes)
        elif strategy_type == StrategyType.RATIO_SPREAD:
            return self._build_ratio(intent, target_delta_range, spread_width, spot, risk_free, skew, option_quotes)
        return None

    def _select_puts_by_delta(self, option_quotes: list, delta_lo: float, delta_hi: float) -> list:
        result = []
        for q in option_quotes:
            if q.option_type != "put":
                continue
            d = abs(q.delta)
            if delta_lo <= d <= delta_hi:
                result.append(q)
        return sorted(result, key=lambda q: abs(q.delta))

    def _select_calls_by_delta(self, option_quotes: list, delta_lo: float, delta_hi: float) -> list:
        result = []
        for q in option_quotes:
            if q.option_type != "call":
                continue
            d = abs(q.delta)
            if delta_lo <= d <= delta_hi:
                result.append(q)
        return sorted(result, key=lambda q: abs(q.delta))

    def _build_vertical(
        self,
        intent: StrategyIntent,
        target_delta_range: Tuple[float, float],
        spread_width: float,
        spot: float,
        risk_free: float,
        skew: float,
        option_quotes: list,
    ) -> Optional[CandidateStructure]:
        if intent.direction in ("defensive", "defensive_offensive"):
            return self._build_put_vertical(intent, target_delta_range, spread_width, spot, risk_free, skew, option_quotes)
        elif intent.direction == "offensive":
            return self._build_put_vertical(intent, target_delta_range, spread_width, spot, risk_free, skew, option_quotes)
        elif intent.direction == "neutral":
            return self._build_strangle_vertical(intent, target_delta_range, spread_width, spot, risk_free, skew, option_quotes)
        return None

    def _build_put_vertical(
        self,
        intent: StrategyIntent,
        target_delta_range: Tuple[float, float],
        spread_width: float,
        spot: float,
        risk_free: float,
        skew: float,
        option_quotes: list,
    ) -> Optional[CandidateStructure]:
        short_puts = self._select_puts_by_delta(option_quotes, target_delta_range[0], target_delta_range[1])
        if not short_puts:
            return None
        short_q = short_puts[0]
        long_strike = short_q.strike - spread_width
        long_puts = [q for q in option_quotes if q.option_type == "put" and abs(q.strike - long_strike) < spread_width * 0.5]
        if not long_puts:
            long_q = min(
                [q for q in option_quotes if q.option_type == "put" and q.strike < short_q.strike],
                key=lambda q: abs(q.strike - long_strike),
                default=None,
            )
            if long_q is None:
                return None
        else:
            long_q = long_puts[0]
        short_leg = OptionLeg(
            symbol=short_q.symbol,
            option_type="put",
            side=OrderSide.SELL,
            strike=short_q.strike,
            expiry=short_q.expiry,
            quantity=1.0,
            delta=short_q.delta,
            premium=(short_q.bid + short_q.ask) / 2.0 if short_q.ask > 0 else short_q.bid,
        )
        long_leg = OptionLeg(
            symbol=long_q.symbol,
            option_type="put",
            side=OrderSide.BUY,
            strike=long_q.strike,
            expiry=long_q.expiry,
            quantity=1.0,
            delta=long_q.delta,
            premium=(long_q.bid + long_q.ask) / 2.0 if long_q.ask > 0 else long_q.bid,
        )
        return self._assemble_candidate(StrategyType.VERTICAL_SPREAD, (short_leg, long_leg), spot, risk_free, skew, short_q, long_q)

    def _build_strangle_vertical(
        self,
        intent: StrategyIntent,
        target_delta_range: Tuple[float, float],
        spread_width: float,
        spot: float,
        risk_free: float,
        skew: float,
        option_quotes: list,
    ) -> Optional[CandidateStructure]:
        puts = self._select_puts_by_delta(option_quotes, 0.05, 0.15)
        calls = self._select_calls_by_delta(option_quotes, 0.05, 0.15)
        if not puts or not calls:
            return None
        put_q = puts[0]
        call_q = calls[0]
        put_leg = OptionLeg(
            symbol=put_q.symbol,
            option_type="put",
            side=OrderSide.SELL,
            strike=put_q.strike,
            expiry=put_q.expiry,
            quantity=1.0,
            delta=put_q.delta,
            premium=(put_q.bid + put_q.ask) / 2.0 if put_q.ask > 0 else put_q.bid,
        )
        call_leg = OptionLeg(
            symbol=call_q.symbol,
            option_type="call",
            side=OrderSide.SELL,
            strike=call_q.strike,
            expiry=call_q.expiry,
            quantity=1.0,
            delta=call_q.delta,
            premium=(call_q.bid + call_q.ask) / 2.0 if call_q.ask > 0 else call_q.bid,
        )
        return self._assemble_candidate(StrategyType.VERTICAL_SPREAD, (put_leg, call_leg), spot, risk_free, skew, put_q, call_q)

    def _build_calendar(
        self,
        intent: StrategyIntent,
        target_delta_range: Tuple[float, float],
        spread_width: float,
        spot: float,
        risk_free: float,
        skew: float,
        option_quotes: list,
    ) -> Optional[CandidateStructure]:
        near_puts = self._select_puts_by_delta(option_quotes, target_delta_range[0], target_delta_range[1])
        if not near_puts:
            return None
        near_q = near_puts[0]
        same_strike_puts = [q for q in option_quotes if q.option_type == "put" and abs(q.strike - near_q.strike) < 1e-6 and q.expiry > near_q.expiry]
        if not same_strike_puts:
            return None
        far_q = min(same_strike_puts, key=lambda q: q.expiry)
        short_leg = OptionLeg(
            symbol=near_q.symbol,
            option_type="put",
            side=OrderSide.SELL,
            strike=near_q.strike,
            expiry=near_q.expiry,
            quantity=1.0,
            delta=near_q.delta,
            premium=(near_q.bid + near_q.ask) / 2.0 if near_q.ask > 0 else near_q.bid,
        )
        long_leg = OptionLeg(
            symbol=far_q.symbol,
            option_type="put",
            side=OrderSide.BUY,
            strike=far_q.strike,
            expiry=far_q.expiry,
            quantity=1.0,
            delta=far_q.delta,
            premium=(far_q.bid + far_q.ask) / 2.0 if far_q.ask > 0 else far_q.bid,
        )
        return self._assemble_candidate(StrategyType.CALENDAR_SPREAD, (short_leg, long_leg), spot, risk_free, skew, near_q, far_q)

    def _build_ratio(
        self,
        intent: StrategyIntent,
        target_delta_range: Tuple[float, float],
        spread_width: float,
        spot: float,
        risk_free: float,
        skew: float,
        option_quotes: list,
    ) -> Optional[CandidateStructure]:
        short_puts = self._select_puts_by_delta(option_quotes, target_delta_range[0], target_delta_range[1])
        if not short_puts:
            return None
        short_q = short_puts[0]
        long_strike = short_q.strike - spread_width
        long_puts = [q for q in option_quotes if q.option_type == "put" and abs(q.strike - long_strike) < spread_width * 0.5]
        if not long_puts:
            long_q = min(
                [q for q in option_quotes if q.option_type == "put" and q.strike < short_q.strike],
                key=lambda q: abs(q.strike - long_strike),
                default=None,
            )
            if long_q is None:
                return None
        else:
            long_q = long_puts[0]
        short_leg = OptionLeg(
            symbol=short_q.symbol,
            option_type="put",
            side=OrderSide.SELL,
            strike=short_q.strike,
            expiry=short_q.expiry,
            quantity=2.0,
            delta=short_q.delta,
            premium=(short_q.bid + short_q.ask) / 2.0 if short_q.ask > 0 else short_q.bid,
        )
        long_leg = OptionLeg(
            symbol=long_q.symbol,
            option_type="put",
            side=OrderSide.BUY,
            strike=long_q.strike,
            expiry=long_q.expiry,
            quantity=1.0,
            delta=long_q.delta,
            premium=(long_q.bid + long_q.ask) / 2.0 if long_q.ask > 0 else long_q.bid,
        )
        return self._assemble_candidate(StrategyType.RATIO_SPREAD, (short_leg, long_leg), spot, risk_free, skew, short_q, long_q)

    def _assemble_candidate(
        self,
        strategy_type: StrategyType,
        legs: Tuple[OptionLeg, ...],
        spot: float,
        risk_free: float,
        skew: float,
        q_short,
        q_long,
    ) -> CandidateStructure:
        net_delta = 0.0
        net_gamma = 0.0
        net_theta = 0.0
        net_vega = 0.0
        net_premium = 0.0
        for leg in legs:
            sign = 1.0 if leg.side == OrderSide.BUY else -1.0
            net_delta += sign * leg.delta * leg.quantity
            net_premium += sign * leg.premium * leg.quantity
        net_delta = float(net_delta)
        net_premium = float(net_premium)
        if strategy_type == StrategyType.VERTICAL_SPREAD:
            strikes = [l.strike for l in legs]
            max_loss = abs(max(strikes) - min(strikes)) - abs(net_premium)
        elif strategy_type == StrategyType.RATIO_SPREAD:
            strikes = [l.strike for l in legs]
            max_loss = abs(max(strikes) - min(strikes)) * 2.0 - abs(net_premium)
        else:
            max_loss = abs(net_premium) * 3.0
        max_loss = max(max_loss, 0.01)
        theoretical_pnl_ratio = abs(net_premium) / max_loss if max_loss > 0 else 0.0
        liquidity_score = min(q_short.open_interest, q_long.open_interest) / max(max(q_short.open_interest, q_long.open_interest), 1.0)
        skew_efficiency = abs(skew) / (abs(skew) + 0.01)
        pnl_norm = min(theoretical_pnl_ratio / 1.0, 1.0)
        greeks_norm = 1.0 - min(abs(net_delta) / 0.30, 1.0)
        liq_norm = min(liquidity_score, 1.0)
        skew_norm = min(skew_efficiency, 1.0)
        composite_score = (
            self._weight_pnl * pnl_norm
            + self._weight_greeks * greeks_norm
            + self._weight_liquidity * liq_norm
            + self._weight_skew * skew_norm
        )
        return CandidateStructure(
            strategy_type=strategy_type,
            legs=legs,
            net_delta=net_delta,
            net_gamma=net_gamma,
            net_theta=net_theta,
            net_vega=net_vega,
            theoretical_pnl_ratio=theoretical_pnl_ratio,
            max_loss=max_loss,
            liquidity_score=liquidity_score,
            skew_efficiency=skew_efficiency,
            composite_score=composite_score,
        )