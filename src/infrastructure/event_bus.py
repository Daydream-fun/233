import asyncio
import heapq
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set


@dataclass(order=True)
class _PrioritizedEvent:
    priority: int
    sort_key: float = field(compare=True)
    event_type: str = field(compare=False)
    payload: Any = field(compare=False)
    filter_tags: Set[str] = field(compare=False, default_factory=set)


class EventBus:

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[Callable]] = {}
        self._async_subscribers: Dict[str, List[Callable]] = {}
        self._filters: Dict[str, List[Callable[[dict], bool]]] = {}
        self._lock = threading.Lock()
        self._event_loop: Optional[asyncio.AbstractEventLoop] = None
        self._running = False

    def subscribe(
        self,
        event_type: str,
        callback: Callable[[dict], Any],
        filter_fn: Optional[Callable[[dict], bool]] = None,
    ) -> None:
        with self._lock:
            if asyncio.iscoroutinefunction(callback):
                self._async_subscribers.setdefault(event_type, []).append(callback)
            else:
                self._subscribers.setdefault(event_type, []).append(callback)
            if filter_fn is not None:
                self._filters.setdefault(event_type, []).append(filter_fn)

    def unsubscribe(self, event_type: str, callback: Callable) -> None:
        with self._lock:
            if event_type in self._subscribers:
                self._subscribers[event_type] = [
                    cb for cb in self._subscribers[event_type] if cb is not callback
                ]
            if event_type in self._async_subscribers:
                self._async_subscribers[event_type] = [
                    cb for cb in self._async_subscribers[event_type] if cb is not callback
                ]

    def publish(
        self,
        event_type: str,
        payload: Any = None,
        priority: int = 0,
        filter_tags: Optional[Set[str]] = None,
    ) -> None:
        event = _PrioritizedEvent(
            priority=priority,
            sort_key=time.time(),
            event_type=event_type,
            payload=payload,
            filter_tags=filter_tags or set(),
        )
        self._dispatch(event)

    def _dispatch(self, event: _PrioritizedEvent) -> None:
        with self._lock:
            sync_cbs = list(self._subscribers.get(event.event_type, []))
            async_cbs = list(self._async_subscribers.get(event.event_type, []))
            filter_fns = list(self._filters.get(event.event_type, []))

        message = {
            "event_type": event.event_type,
            "payload": event.payload,
            "priority": event.priority,
            "filter_tags": event.filter_tags,
            "timestamp": event.sort_key,
        }

        if filter_fns:
            passed = all(fn(message) for fn in filter_fns)
            if not passed:
                return

        for cb in sync_cbs:
            try:
                cb(message)
            except Exception:
                pass

        if async_cbs:
            self._dispatch_async(async_cbs, message)

    def _dispatch_async(self, callbacks: List[Callable], message: dict) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            for cb in callbacks:
                try:
                    asyncio.ensure_future(cb(message))
                except Exception:
                    pass
        else:
            try:
                loop = asyncio.new_event_loop()
                for cb in callbacks:
                    try:
                        loop.run_until_complete(cb(message))
                    except Exception:
                        pass
                loop.close()
            except Exception:
                pass

    async def publish_async(
        self,
        event_type: str,
        payload: Any = None,
        priority: int = 0,
        filter_tags: Optional[Set[str]] = None,
    ) -> None:
        event = _PrioritizedEvent(
            priority=priority,
            sort_key=time.time(),
            event_type=event_type,
            payload=payload,
            filter_tags=filter_tags or set(),
        )
        with self._lock:
            sync_cbs = list(self._subscribers.get(event.event_type, []))
            async_cbs = list(self._async_subscribers.get(event.event_type, []))
            filter_fns = list(self._filters.get(event.event_type, []))

        message = {
            "event_type": event.event_type,
            "payload": event.payload,
            "priority": event.priority,
            "filter_tags": event.filter_tags,
            "timestamp": event.sort_key,
        }

        if filter_fns:
            passed = all(fn(message) for fn in filter_fns)
            if not passed:
                return

        for cb in sync_cbs:
            try:
                cb(message)
            except Exception:
                pass

        for cb in async_cbs:
            try:
                await cb(message)
            except Exception:
                pass

    def clear(self) -> None:
        with self._lock:
            self._subscribers.clear()
            self._async_subscribers.clear()
            self._filters.clear()