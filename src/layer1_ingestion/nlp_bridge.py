import asyncio
import math
import time
from typing import Any, Dict, Optional, Protocol, Tuple, runtime_checkable

import structlog

from src.infrastructure.redis_bus import IRedisStateBus

logger = structlog.get_logger(__name__)

_NLP_OUTPUT_MIN = -1.0
_NLP_OUTPUT_MAX = 1.0
_NLP_TIMEOUT_SECONDS = 60
_NLP_SLOW_BUS_PREFIX = "hmm:"
_SENTIMENT_KEY = "nlp:sentiment_score"
_HAWK_DOVE_KEY = "nlp:hawk_dove_index"
_NLP_TTL_SECONDS = 86400


@runtime_checkable
class INLPServiceAPI(Protocol):

    async def analyze_sentiment(self, text: str) -> float: ...

    async def compute_hawk_dove_index(self, text: str) -> float: ...


class NLPBridge:

    def __init__(
        self,
        redis_bus: IRedisStateBus,
        nlp_service: Optional[INLPServiceAPI] = None,
        nlp_host: str = "localhost",
        nlp_port: int = 8100,
        timeout_seconds: int = 60,
        redis_key_sentiment: str = "nlp:sentiment_score",
        redis_key_hawk_dove: str = "nlp:hawk_dove_index",
        redis_ttl_hours: int = 24,
    ) -> None:
        self._redis_bus = redis_bus
        self._nlp_service = nlp_service
        self._nlp_host = nlp_host
        self._nlp_port = nlp_port
        self._timeout_seconds = timeout_seconds
        self._sentiment_key = redis_key_sentiment
        self._hawk_dove_key = redis_key_hawk_dove
        self._ttl_seconds = redis_ttl_hours * 3600
        self._last_valid_sentiment: Optional[float] = None
        self._last_valid_hawk_dove: Optional[float] = None
        self._last_valid_sentiment_ts: float = 0.0
        self._last_valid_hawk_dove_ts: float = 0.0
        self._lock = asyncio.Lock()

    @staticmethod
    def _clamp_nlp_output(value: float, name: str) -> float:
        if math.isnan(value) or math.isinf(value):
            logger.warning("nlp.invalid_output", name=name, value=value, clamped=0.0)
            return 0.0
        if value < _NLP_OUTPUT_MIN:
            logger.warning("nlp.below_min_clamped", name=name, value=value, min=_NLP_OUTPUT_MIN)
            return _NLP_OUTPUT_MIN
        if value > _NLP_OUTPUT_MAX:
            logger.warning("nlp.above_max_clamped", name=name, value=value, max=_NLP_OUTPUT_MAX)
            return _NLP_OUTPUT_MAX
        return value

    async def _call_nlp_sentiment(self, text: str) -> Optional[float]:
        if self._nlp_service is not None:
            try:
                result = await asyncio.wait_for(
                    self._nlp_service.analyze_sentiment(text),
                    timeout=self._timeout_seconds,
                )
                return float(result)
            except asyncio.TimeoutError:
                logger.error("nlp.sentiment_timeout", timeout=self._timeout_seconds)
                return None
            except Exception as exc:
                logger.error("nlp.sentiment_error", error=str(exc))
                return None

        try:
            import aiohttp

            url = f"http://{self._nlp_host}:{self._nlp_port}/sentiment"
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json={"text": text},
                    timeout=aiohttp.ClientTimeout(total=self._timeout_seconds),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return float(data.get("score", 0.0))
                    logger.error("nlp.sentiment_http_error", status=resp.status)
                    return None
        except asyncio.TimeoutError:
            logger.error("nlp.sentiment_timeout", timeout=self._timeout_seconds)
            return None
        except Exception as exc:
            logger.error("nlp.sentiment_connection_error", error=str(exc))
            return None

    async def _call_nlp_hawk_dove(self, text: str) -> Optional[float]:
        if self._nlp_service is not None:
            try:
                result = await asyncio.wait_for(
                    self._nlp_service.compute_hawk_dove_index(text),
                    timeout=self._timeout_seconds,
                )
                return float(result)
            except asyncio.TimeoutError:
                logger.error("nlp.hawk_dove_timeout", timeout=self._timeout_seconds)
                return None
            except Exception as exc:
                logger.error("nlp.hawk_dove_error", error=str(exc))
                return None

        try:
            import aiohttp

            url = f"http://{self._nlp_host}:{self._nlp_port}/hawk_dove"
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json={"text": text},
                    timeout=aiohttp.ClientTimeout(total=self._timeout_seconds),
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return float(data.get("index", 0.0))
                    logger.error("nlp.hawk_dove_http_error", status=resp.status)
                    return None
        except asyncio.TimeoutError:
            logger.error("nlp.hawk_dove_timeout", timeout=self._timeout_seconds)
            return None
        except Exception as exc:
            logger.error("nlp.hawk_dove_connection_error", error=str(exc))
            return None

    async def process_text(self, text: str) -> Tuple[float, float]:
        async with self._lock:
            sentiment_raw = await self._call_nlp_sentiment(text)
            hawk_dove_raw = await self._call_nlp_hawk_dove(text)

        sentiment: float
        if sentiment_raw is not None:
            sentiment = self._clamp_nlp_output(sentiment_raw, "sentiment")
            self._last_valid_sentiment = sentiment
            self._last_valid_sentiment_ts = time.time()
        elif self._last_valid_sentiment is not None:
            sentiment = self._last_valid_sentiment
            logger.warning("nlp.sentiment_using_last_valid", value=sentiment)
        else:
            sentiment = 0.0
            logger.error("nlp.sentiment_no_data_available")

        hawk_dove: float
        if hawk_dove_raw is not None:
            hawk_dove = self._clamp_nlp_output(hawk_dove_raw, "hawk_dove")
            self._last_valid_hawk_dove = hawk_dove
            self._last_valid_hawk_dove_ts = time.time()
        elif self._last_valid_hawk_dove is not None:
            hawk_dove = self._last_valid_hawk_dove
            logger.warning("nlp.hawk_dove_using_last_valid", value=hawk_dove)
        else:
            hawk_dove = 0.0
            logger.error("nlp.hawk_dove_no_data_available")

        self._write_to_redis_slow_bus(sentiment, hawk_dove)
        return sentiment, hawk_dove

    def _write_to_redis_slow_bus(self, sentiment: float, hawk_dove: float) -> None:
        try:
            self._redis_bus.set(
                self._sentiment_key,
                {
                    "value": sentiment,
                    "timestamp": time.time(),
                    "clamped_range": [_NLP_OUTPUT_MIN, _NLP_OUTPUT_MAX],
                },
                ttl_seconds=self._ttl_seconds,
            )
            self._redis_bus.set(
                self._hawk_dove_key,
                {
                    "value": hawk_dove,
                    "timestamp": time.time(),
                    "clamped_range": [_NLP_OUTPUT_MIN, _NLP_OUTPUT_MAX],
                },
                ttl_seconds=self._ttl_seconds,
            )
            self._redis_bus.publish(
                f"{_NLP_SLOW_BUS_PREFIX}nlp_output",
                {
                    "sentiment_score": sentiment,
                    "hawk_dove_index": hawk_dove,
                    "timestamp": time.time(),
                },
            )
            logger.debug(
                "nlp.written_to_slow_bus",
                sentiment=sentiment,
                hawk_dove=hawk_dove,
            )
        except Exception as exc:
            logger.error("nlp.redis_write_failed", error=str(exc))

    async def process_queue(self, max_items: int = 100) -> int:
        processed = 0
        for _ in range(max_items):
            try:
                raw = self._redis_bus.get("nlp:parse:queue")
                if raw is None:
                    break
                text = raw.get("content", "")
                if not text:
                    continue
                await self.process_text(text)
                processed += 1
            except Exception as exc:
                logger.error("nlp.queue_item_error", error=str(exc))
                break
        return processed