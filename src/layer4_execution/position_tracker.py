from __future__ import annotations

import time
from dataclasses import asdict
from typing import Any, Dict, List, Optional

import structlog

from src.models.enums import OrderSide
from src.models.position_order import PositionData

logger = structlog.get_logger(__name__)


class PositionTracker:
    def __init__(
        self,
        max_portfolio_delta: float = 0.30,
        max_portfolio_vega: float = 1000.0,
    ) -> None:
        self._positions: Dict[str, PositionData] = {}
        self._max_portfolio_delta = max_portfolio_delta
        self._max_portfolio_vega = max_portfolio_vega

    def on_fill(self, position: PositionData) -> None:
        existing = self._positions.get(position.symbol)
        if existing is None:
            self._positions[position.symbol] = position
        else:
            if position.side == existing.side:
                new_qty = existing.quantity + position.quantity
                new_entry = (
                    existing.entry_price * existing.quantity + position.entry_price * position.quantity
                ) / new_qty
                new_pnl = existing.unrealized_pnl + position.unrealized_pnl
                self._positions[position.symbol] = PositionData(
                    symbol=position.symbol,
                    side=existing.side,
                    quantity=new_qty,
                    entry_price=new_entry,
                    current_price=position.current_price,
                    unrealized_pnl=new_pnl,
                    delta=existing.delta + position.delta,
                    gamma=existing.gamma + position.gamma,
                    vega=existing.vega + position.vega,
                    dte=position.dte,
                )
            else:
                if position.quantity >= existing.quantity:
                    self._positions.pop(position.symbol, None)
                else:
                    remaining = existing.quantity - position.quantity
                    self._positions[position.symbol] = PositionData(
                        symbol=existing.symbol,
                        side=existing.side,
                        quantity=remaining,
                        entry_price=existing.entry_price,
                        current_price=existing.current_price,
                        unrealized_pnl=existing.unrealized_pnl * (remaining / existing.quantity),
                        delta=existing.delta * (remaining / existing.quantity),
                        gamma=existing.gamma * (remaining / existing.quantity),
                        vega=existing.vega * (remaining / existing.quantity),
                        dte=existing.dte,
                    )

        logger.debug(
            "position_tracker.on_fill",
            symbol=position.symbol,
            net_delta=self.net_delta,
            net_vega=self.net_vega,
        )

    def remove_position(self, symbol: str) -> None:
        self._positions.pop(symbol, None)

    def has_position(self, symbol: str) -> bool:
        return symbol in self._positions

    def update_price(self, symbol: str, current_price: float) -> None:
        pos = self._positions.get(symbol)
        if pos is None:
            return
        pnl = (current_price - pos.entry_price) * pos.quantity
        if pos.side == OrderSide.SELL:
            pnl = -pnl
        self._positions[symbol] = PositionData(
            symbol=pos.symbol,
            side=pos.side,
            quantity=pos.quantity,
            entry_price=pos.entry_price,
            current_price=current_price,
            unrealized_pnl=pnl,
            delta=pos.delta,
            gamma=pos.gamma,
            vega=pos.vega,
            dte=pos.dte,
        )

    @property
    def net_delta(self) -> float:
        return sum(p.delta * p.quantity for p in self._positions.values())

    @property
    def net_gamma(self) -> float:
        return sum(p.gamma * p.quantity for p in self._positions.values())

    @property
    def net_vega(self) -> float:
        return sum(p.vega * p.quantity for p in self._positions.values())

    def is_delta_limit_breached(self) -> bool:
        return abs(self.net_delta) > self._max_portfolio_delta

    def is_vega_limit_breached(self) -> bool:
        return abs(self.net_vega) > self._max_portfolio_vega

    def get_snapshot(self) -> Dict[str, Any]:
        return {
            "net_delta": self.net_delta,
            "net_gamma": self.net_gamma,
            "net_vega": self.net_vega,
            "position_count": len(self._positions),
            "delta_limit_breached": self.is_delta_limit_breached(),
            "vega_limit_breached": self.is_vega_limit_breached(),
            "positions": {k: asdict(v) for k, v in self._positions.items()},
            "timestamp": time.time(),
        }

    def get_positions_list(self) -> List[PositionData]:
        return list(self._positions.values())