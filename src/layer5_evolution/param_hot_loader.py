import json
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import structlog
from watchdog.events import FileSystemEventHandler, FileModifiedEvent, FileCreatedEvent
from watchdog.observers import Observer

from src.infrastructure.redis_bus import RedisStateBus
from src.layer5_evolution.parameter_moat import ParameterMoat


class RLParamsFileHandler(FileSystemEventHandler):

    def __init__(
        self,
        file_path: str,
        on_change: Callable[[Dict[str, Any]], None],
    ) -> None:
        super().__init__()
        self._file_path = Path(file_path).resolve()
        self._on_change = on_change
        self._last_modified: float = 0.0

    def on_modified(self, event: FileModifiedEvent) -> None:
        src_path = Path(event.src_path).resolve()
        if src_path == self._file_path:
            now = time.time()
            if now - self._last_modified < 1.0:
                return
            self._last_modified = now
            self._process_file()

    def on_created(self, event: FileCreatedEvent) -> None:
        src_path = Path(event.src_path).resolve()
        if src_path == self._file_path:
            now = time.time()
            if now - self._last_modified < 1.0:
                return
            self._last_modified = now
            self._process_file()

    def _process_file(self) -> None:
        try:
            with open(self._file_path, "r", encoding="utf-8") as f:
                raw = f.read()
            params = json.loads(raw)
            if not isinstance(params, dict):
                return
            self._on_change(params)
        except json.JSONDecodeError as exc:
            self._on_change({"_parse_error": str(exc)})
        except Exception as exc:
            self._on_change({"_parse_error": str(exc)})


class ParamHotLoader:

    def __init__(
        self,
        config_path: str = "config/rl_params.json",
        redis_bus: Optional[RedisStateBus] = None,
        debounce_seconds: float = 1.0,
    ) -> None:
        self._logger = structlog.get_logger("param_hot_loader")
        self._config_path = Path(config_path).resolve()
        self._redis_bus = redis_bus
        self._debounce_seconds = debounce_seconds
        self._moat = ParameterMoat()
        self._observer: Optional[Observer] = None
        self._current_params: Dict[str, Any] = {}
        self._subscribers: List[Callable[[Dict[str, Any]], None]] = []
        self._last_load_time: float = 0.0
        self._load_count: int = 0
        self._known_schema_version: str = "1.0"

        self._handler = RLParamsFileHandler(
            file_path=str(self._config_path),
            on_change=self._on_file_change,
        )

    def start(self) -> None:
        self._load_params()

        watch_dir = self._config_path.parent
        self._observer = Observer()
        self._observer.schedule(
            self._handler,
            str(watch_dir),
            recursive=False,
        )
        self._observer.daemon = True
        self._observer.start()

        self._logger.info(
            "param_hot_loader.started",
            config_path=str(self._config_path),
            watch_dir=str(watch_dir),
        )

    def stop(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5.0)
            self._observer = None
            self._logger.info("param_hot_loader.stopped")

    def _load_params(self) -> None:
        try:
            with open(self._config_path, "r", encoding="utf-8") as f:
                raw = f.read()
            params = json.loads(raw)
            if not isinstance(params, dict):
                self._logger.error(
                    "param_hot_loader.invalid_format",
                    message="参数文件内容不是JSON对象",
                )
                return
            self._apply_params(params)
        except json.JSONDecodeError as exc:
            self._logger.error(
                "param_hot_loader.parse_error",
                message="JSON解析失败，保留旧参数",
                error=str(exc),
            )
        except FileNotFoundError:
            self._logger.error(
                "param_hot_loader.file_not_found",
                path=str(self._config_path),
            )
        except Exception as exc:
            self._logger.error(
                "param_hot_loader.load_error",
                message="加载参数失败，保留旧参数",
                error=str(exc),
            )

    def _on_file_change(self, params: Dict[str, Any]) -> None:
        if "_parse_error" in params:
            self._logger.error(
                "param_hot_loader.parse_error",
                message="JSON解析失败，保留旧参数",
                error=params["_parse_error"],
            )
            return
        self._apply_params(params)

    def _apply_params(self, params: Dict[str, Any]) -> None:
        compatible_params = self._make_backward_compatible(params)
        enforced_params = self._moat.enforce(compatible_params)

        self._current_params = enforced_params
        self._last_load_time = time.time()
        self._load_count += 1

        if "schema_version" in params:
            self._known_schema_version = params["schema_version"]

        self._push_to_redis(enforced_params)
        self._notify_subscribers(enforced_params)

        self._logger.info(
            "param_hot_loader.params_applied",
            load_count=self._load_count,
            keys=list(enforced_params.keys()),
        )

    def _make_backward_compatible(self, params: Dict[str, Any]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for key, value in params.items():
            if key == "schema_version":
                continue
            if key in self._current_params or not self._current_params:
                result[key] = value
            else:
                result[key] = value
        return result

    def _push_to_redis(self, params: Dict[str, Any]) -> None:
        if self._redis_bus is None:
            return
        try:
            self._redis_bus.set("rl:params", params, ttl_seconds=3600)
            self._redis_bus.publish("rl:param_update", params)
        except Exception as exc:
            self._logger.error(
                "param_hot_loader.redis_push_error",
                error=str(exc),
            )

    def _notify_subscribers(self, params: Dict[str, Any]) -> None:
        for callback in self._subscribers:
            try:
                callback(params)
            except Exception as exc:
                self._logger.error(
                    "param_hot_loader.subscriber_error",
                    error=str(exc),
                )

    def subscribe(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def get_current_params(self) -> Dict[str, Any]:
        return dict(self._current_params)

    def get_load_count(self) -> int:
        return self._load_count

    def get_last_load_time(self) -> float:
        return self._last_load_time

    def force_reload(self) -> None:
        self._load_params()