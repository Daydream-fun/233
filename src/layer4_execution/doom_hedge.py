import asyncio
import time
from typing import Any, Dict, List, Optional

import structlog

from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI
from src.models.enums import OrderSide
from src.models.market_data import OptionChainData, OptionQuote
from src.models.risk_control import RiskControlParams

logger = structlog.get_logger(__name__)


class DoomHedgeManager:

    def __init__(
        self,
        exchange_api: IOKXExchangeAPI,
        allocation_rate_min: float = 0.05,
        allocation_rate_max: float = 0.10,
        put_delta_max: float = 0.02,
        put_min_dte: int = 180,
        failure_alert_days: int = 7,
        redis_bus=None,
    ) -> None:
        self._api = exchange_api
        self._allocation_rate_min = allocation_rate_min
        self._allocation_rate_max = allocation_rate_max
        self._put_delta_max = put_delta_max
        self._put_min_dte = put_min_dte
        self._failure_alert_days = failure_alert_days
        self._redis_bus = redis_bus
        self._hedge_account_balance: float = 0.0
        self._pending_cash: float = 0.0
        self._consecutive_purchase_failures: int = 0
        self._last_purchase_attempt_day: float = 0.0
        self._held_puts: List[Dict[str, Any]] = []

    async def process_profit_allocation(self, profit_premium: float) -> Dict[str, Any]:
        if profit_premium <= 0.0:
            logger.debug("doom_hedge.no_profit_to_allocate", profit_premium=profit_premium)
            return {"status": "skipped", "reason": "no_profit"}

        import random
        rate = random.uniform(self._allocation_rate_min, self._allocation_rate_max)
        allocation_amount = profit_premium * rate

        transfer_result = await self._transfer_to_hedge_account(allocation_amount)
        if transfer_result.get("status") == "failed":
            logger.error(
                "doom_hedge.transfer_failed",
                allocation_amount=allocation_amount,
                error=transfer_result.get("error", ""),
            )
            return {"status": "transfer_failed", "amount": allocation_amount}

        self._hedge_account_balance += allocation_amount
        self._pending_cash += allocation_amount

        logger.info(
            "doom_hedge.allocation_transferred",
            profit_premium=profit_premium,
            rate=round(rate, 4),
            allocation_amount=allocation_amount,
            hedge_balance=self._hedge_account_balance,
        )

        purchase_result = await self._attempt_doom_put_purchase()
        return {
            "status": "allocated",
            "allocation_amount": allocation_amount,
            "rate": rate,
            "purchase_result": purchase_result,
        }

    async def _transfer_to_hedge_account(self, amount: float) -> Dict[str, Any]:
        try:
            result = await self._api.transfer_between_accounts(
                currency="USDT",
                amount=amount,
                from_account="main",
                to_account="hedge",
            )
            logger.info(
                "doom_hedge.transfer_success",
                amount=amount,
                from_account="main",
                to_account="hedge",
            )
            return result
        except Exception as exc:
            logger.error("doom_hedge.transfer_error", amount=amount, error=str(exc))
            return {"status": "failed", "error": str(exc)}

    async def _attempt_doom_put_purchase(self, force_attempt: bool = False) -> Dict[str, Any]:
        if self._pending_cash <= 0.0:
            return {"status": "no_pending_cash"}

        now = time.time()
        current_day = now / 86400.0
        last_day = self._last_purchase_attempt_day
        if not force_attempt and current_day - last_day < 1.0 and self._consecutive_purchase_failures > 0:
            return {"status": "retry_not_due", "next_retry_day": last_day + 1.0}

        self._last_purchase_attempt_day = current_day

        try:
            option_chain = await self._api.get_option_chain("BTC-USD")
        except Exception as exc:
            self._consecutive_purchase_failures += 1
            self._check_failure_alert()
            logger.error("doom_hedge.chain_fetch_failed", error=str(exc))
            return {"status": "chain_fetch_failed"}

        candidate = self._find_doom_put(option_chain)
        if candidate is None:
            self._consecutive_purchase_failures += 1
            self._check_failure_alert()
            logger.warning(
                "doom_hedge.no_suitable_put",
                pending_cash=self._pending_cash,
                consecutive_failures=self._consecutive_purchase_failures,
            )
            return {"status": "no_suitable_contract"}

        if candidate.ask <= 0.0 or candidate.volume < 1.0:
            self._consecutive_purchase_failures += 1
            self._check_failure_alert()
            logger.warning(
                "doom_hedge.insufficient_liquidity",
                symbol=candidate.symbol,
                ask=candidate.ask,
                volume=candidate.volume,
            )
            return {"status": "insufficient_liquidity"}

        cost = candidate.ask
        if cost > self._pending_cash:
            logger.warning(
                "doom_hedge.insufficient_cash_for_put",
                cost=cost,
                pending_cash=self._pending_cash,
            )
            return {"status": "insufficient_cash"}

        try:
            order_result = await self._api.submit_limit_order(
                symbol=candidate.symbol,
                side=OrderSide.BUY,
                quantity=1.0,
                price=candidate.ask,
            )
            if order_result.status in ("filled", "partial"):
                self._pending_cash -= cost
                self._consecutive_purchase_failures = 0
                self._held_puts.append({
                    "symbol": candidate.symbol,
                    "strike": candidate.strike,
                    "expiry": candidate.expiry,
                    "delta": candidate.delta,
                    "cost": cost,
                    "purchase_time": now,
                })
                logger.info(
                    "doom_hedge.put_purchased",
                    symbol=candidate.symbol,
                    strike=candidate.strike,
                    delta=candidate.delta,
                    cost=cost,
                )
                return {"status": "purchased", "symbol": candidate.symbol, "cost": cost}
            else:
                self._consecutive_purchase_failures += 1
                self._check_failure_alert()
                logger.warning(
                    "doom_hedge.put_order_failed",
                    symbol=candidate.symbol,
                    status=order_result.status,
                )
                return {"status": "order_failed", "order_status": order_result.status}

        except Exception as exc:
            self._consecutive_purchase_failures += 1
            self._check_failure_alert()
            logger.error("doom_hedge.put_purchase_error", symbol=candidate.symbol, error=str(exc))
            return {"status": "purchase_error", "error": str(exc)}

    def _find_doom_put(self, chain: OptionChainData) -> Optional[OptionQuote]:
        now = time.time()
        min_dte_seconds = self._put_min_dte * 86400.0
        candidates = []

        for quote in chain.quotes:
            if quote.option_type != "put":
                continue
            if abs(quote.delta) > self._put_delta_max:
                continue
            dte_seconds = quote.expiry - now
            if dte_seconds < min_dte_seconds:
                continue
            if quote.ask <= 0.0:
                continue
            if quote.volume < 1.0:
                continue
            candidates.append(quote)

        if not candidates:
            return None

        candidates.sort(key=lambda q: abs(q.delta))
        return candidates[0]

    def _check_failure_alert(self) -> None:
        if self._consecutive_purchase_failures >= self._failure_alert_days:
            logger.critical(
                "doom_hedge.purchase_failure_alert",
                consecutive_failures=self._consecutive_purchase_failures,
                failure_alert_days=self._failure_alert_days,
            )
            if self._redis_bus is not None:
                try:
                    self._redis_bus.publish("system:alert", {
                        "alert_level": "CRITICAL",
                        "alert_type": "doom_hedge_purchase_failure",
                        "consecutive_failures": self._consecutive_purchase_failures,
                        "failure_alert_days": self._failure_alert_days,
                        "timestamp": time.time(),
                    })
                except Exception:
                    pass

    async def daily_retry(self) -> Dict[str, Any]:
        if self._pending_cash <= 0.0:
            return {"status": "no_pending_cash"}
        return await self._attempt_doom_put_purchase()

    @property
    def hedge_account_balance(self) -> float:
        return self._hedge_account_balance

    @property
    def pending_cash(self) -> float:
        return self._pending_cash

    @property
    def held_puts(self) -> List[Dict[str, Any]]:
        return list(self._held_puts)

    @property
    def consecutive_purchase_failures(self) -> int:
        return self._consecutive_purchase_failures


class DoomHedge:

    def __init__(
        self,
        allocation_rate_min: float = 0.05,
        allocation_rate_max: float = 0.10,
        put_delta_max: float = 0.02,
        put_min_dte: int = 180,
        failure_alert_days: int = 7,
    ) -> None:
        self._allocation_rate_min = allocation_rate_min
        self._allocation_rate_max = allocation_rate_max
        self._put_delta_max = put_delta_max
        self._put_min_dte = put_min_dte
        self._failure_alert_days = failure_alert_days
        self._hedge_account_balance: float = 0.0
        self._pending_cash: float = 0.0
        self._consecutive_purchase_failures: int = 0
        self._held_puts: List[Dict[str, Any]] = []

    def should_activate(
        self,
        regime: str,
        net_delta: float,
        max_portfolio_delta: float = 0.30,
    ) -> bool:
        if regime != "panic":
            return False
        if abs(net_delta) > max_portfolio_delta * 0.8:
            return True
        return False

    def compute_allocation(self, profit_premium: float) -> float:
        if profit_premium <= 0.0:
            return 0.0
        import random
        rate = random.uniform(self._allocation_rate_min, self._allocation_rate_max)
        return profit_premium * rate

    def record_put_purchase(self, symbol: str, strike: float, delta: float, cost: float) -> None:
        self._held_puts.append({
            "symbol": symbol,
            "strike": strike,
            "delta": delta,
            "cost": cost,
            "purchase_time": time.time(),
        })
        self._pending_cash -= cost
        self._consecutive_purchase_failures = 0
        logger.info(
            "doom_hedge.put_recorded",
            symbol=symbol,
            strike=strike,
            delta=delta,
            cost=cost,
        )

    def record_purchase_failure(self) -> None:
        self._consecutive_purchase_failures += 1
        if self._consecutive_purchase_failures >= self._failure_alert_days:
            logger.critical(
                "doom_hedge.purchase_failure_alert",
                consecutive_failures=self._consecutive_purchase_failures,
            )

    def get_status(self) -> Dict[str, Any]:
        return {
            "hedge_account_balance": self._hedge_account_balance,
            "pending_cash": self._pending_cash,
            "held_puts": list(self._held_puts),
            "consecutive_purchase_failures": self._consecutive_purchase_failures,
        }

    @property
    def hedge_account_balance_v2(self) -> float:
        return self._hedge_account_balance

    @property
    def pending_cash_v2(self) -> float:
        return self._pending_cash

    @property
    def held_puts_v2(self) -> List[Dict[str, Any]]:
        return list(self._held_puts)

    @property
    def consecutive_purchase_failures_v2(self) -> int:
        return self._consecutive_purchase_failures