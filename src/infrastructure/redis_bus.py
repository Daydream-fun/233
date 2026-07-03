import json
import logging
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional

import redis

logger = logging.getLogger(__name__)

VALID_PREFIXES = ("nlp:", "hmm:", "strategy:", "obi:", "rl:", "system:", "ob:", "execution:", "l4:")


class IRedisStateBus(ABC):

    @abstractmethod
    def publish(self, channel: str, message: dict) -> None:
        ...

    @abstractmethod
    def subscribe(self, channel: str, callback: Callable[[dict], None]) -> None:
        ...

    @abstractmethod
    def publish_batch(self, channel: str, messages: List[dict]) -> None:
        ...

    @abstractmethod
    def set(self, key: str, value: dict, ttl_seconds: Optional[int] = None) -> None:
        ...

    @abstractmethod
    def get(self, key: str) -> Optional[dict]:
        ...


class _InMemoryFallback:

    def __init__(self) -> None:
        self._store: Dict[str, tuple] = {}
        self._pubsub: Dict[str, List[Callable[[dict], None]]] = {}
        self._lock = threading.Lock()

    def publish(self, channel: str, message: dict) -> None:
        with self._lock:
            for cb in self._pubsub.get(channel, []):
                try:
                    cb(message)
                except Exception:
                    pass

    def publish_batch(self, channel: str, messages: List[dict]) -> None:
        for msg in messages:
            self.publish(channel, msg)

    def subscribe(self, channel: str, callback: Callable[[dict], None]) -> None:
        with self._lock:
            self._pubsub.setdefault(channel, []).append(callback)

    def set(self, key: str, value: dict, ttl_seconds: Optional[int] = None) -> None:
        expire_at = (time.time() + ttl_seconds) if ttl_seconds else None
        with self._lock:
            self._store[key] = (value, expire_at)

    def get(self, key: str) -> Optional[dict]:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expire_at = entry
            if expire_at is not None and time.time() > expire_at:
                del self._store[key]
                return None
            return value


class RedisStateBus(IRedisStateBus):

    def __init__(
        self,
        host: str = "localhost",
        port: int = 6379,
        db: int = 0,
        password: Optional[str] = None,
    ) -> None:
        self._fallback = _InMemoryFallback()
        self._redis: Optional[redis.Redis] = None
        self._pubsub: Optional[redis.client.PubSub] = None
        self._subscribers: Dict[str, List[Callable[[dict], None]]] = {}
        self._listener_thread: Optional[threading.Thread] = None
        self._connected = False
        self._version = "1.0"
        try:
            self._redis = redis.Redis(
                host=host, port=port, db=db, password=password,
                socket_connect_timeout=5, socket_timeout=5,
            )
            self._redis.ping()
            self._connected = True
            self._pubsub = self._redis.pubsub()
            logger.info("redis_bus.connected host=%s port=%d db=%d", host, port, db)
        except (redis.ConnectionError, redis.TimeoutError, Exception) as exc:
            self._connected = False
            logger.warning("redis_bus.fallback_to_memory reason=%s", exc)

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _validate_key(self, key: str) -> None:
        if not any(key.startswith(prefix) for prefix in VALID_PREFIXES):
            raise ValueError(
                f"key '{key}' must start with one of {VALID_PREFIXES}"
            )

    def _wrap_message(self, message: dict) -> dict:
        return {
            "schema_version": self._version,
            "payload": message,
            "timestamp": time.time(),
        }

    def _unwrap_message(self, wrapped: dict) -> dict:
        if isinstance(wrapped, dict) and "payload" in wrapped:
            return wrapped["payload"]
        return wrapped

    def publish(self, channel: str, message: dict) -> None:
        wrapped = self._wrap_message(message)
        if self._connected and self._redis:
            try:
                self._redis.publish(channel, json.dumps(wrapped, ensure_ascii=False))
                return
            except (redis.ConnectionError, redis.TimeoutError, Exception) as exc:
                logger.warning("redis_bus.publish_fallback reason=%s", exc)
                self._connected = False
        self._fallback.publish(channel, wrapped)

    def publish_batch(self, channel: str, messages: List[dict]) -> None:
        for msg in messages:
            self.publish(channel, msg)

    def subscribe(self, channel: str, callback: Callable[[dict], None]) -> None:
        self._subscribers.setdefault(channel, []).append(callback)
        if self._connected and self._pubsub:
            try:
                self._pubsub.subscribe(channel)
                if self._listener_thread is None or not self._listener_thread.is_alive():
                    self._listener_thread = threading.Thread(
                        target=self._listen_loop, daemon=True,
                    )
                    self._listener_thread.start()
                return
            except (redis.ConnectionError, redis.TimeoutError, Exception) as exc:
                logger.warning("redis_bus.subscribe_fallback reason=%s", exc)
                self._connected = False
        self._fallback.subscribe(channel, callback)

    def _listen_loop(self) -> None:
        if not self._pubsub:
            return
        while self._connected:
            try:
                message = self._pubsub.get_message(timeout=1.0)
                if message and message["type"] == "message":
                    channel = message["channel"]
                    if isinstance(channel, bytes):
                        channel = channel.decode("utf-8")
                    data = message["data"]
                    if isinstance(data, bytes):
                        data = data.decode("utf-8")
                    try:
                        parsed = json.loads(data)
                        unwrapped = self._unwrap_message(parsed)
                    except (json.JSONDecodeError, Exception):
                        unwrapped = {"raw": data}
                    for cb in self._subscribers.get(channel, []):
                        try:
                            cb(unwrapped)
                        except Exception:
                            pass
            except (redis.ConnectionError, redis.TimeoutError, Exception):
                self._connected = False
                break

    def set(self, key: str, value: dict, ttl_seconds: Optional[int] = None) -> None:
        self._validate_key(key)
        wrapped = self._wrap_message(value)
        serialized = json.dumps(wrapped, ensure_ascii=False)
        if self._connected and self._redis:
            try:
                if ttl_seconds is not None:
                    self._redis.setex(key, ttl_seconds, serialized)
                else:
                    self._redis.set(key, serialized)
                return
            except (redis.ConnectionError, redis.TimeoutError, Exception) as exc:
                logger.warning("redis_bus.set_fallback reason=%s", exc)
                self._connected = False
        self._fallback.set(key, wrapped, ttl_seconds)

    def get(self, key: str) -> Optional[dict]:
        self._validate_key(key)
        if self._connected and self._redis:
            try:
                raw = self._redis.get(key)
                if raw is None:
                    return None
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                parsed = json.loads(raw)
                return self._unwrap_message(parsed)
            except (redis.ConnectionError, redis.TimeoutError, Exception) as exc:
                logger.warning("redis_bus.get_fallback reason=%s", exc)
                self._connected = False
        result = self._fallback.get(key)
        if result is None:
            return None
        return self._unwrap_message(result)

    def close(self) -> None:
        if self._pubsub:
            try:
                self._pubsub.unsubscribe()
                self._pubsub.close()
            except Exception:
                pass
        if self._redis:
            try:
                self._redis.close()
            except Exception:
                pass
        self._connected = False