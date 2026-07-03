from __future__ import annotations

import asyncio
import json
import os
import time
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import redis.asyncio as aioredis
import structlog
import yaml
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.infrastructure.auth import AuthService
from src.infrastructure.metrics import registry as metrics_registry

logger = structlog.get_logger("avv2.api_gateway")

REDIS_CHANNELS = ("ob:*", "hmm:*", "strategy:*", "rl:*", "nlp:*", "system:*")

RL_PARAMS_REQUIRED_FIELDS = {
    "hmm_smoothing_coefficient",
    "kama_efficiency_sensitivity",
    "iv_delta_slope",
}

CONFIG_DIR = Path(os.getenv("AVV_CONFIG_DIR", "./config"))
RL_PARAMS_PATH = CONFIG_DIR / "rl_params.json"
SETTINGS_PATH = CONFIG_DIR / "settings.yaml"


class RlConfigUpdate(BaseModel):
    hmm_smoothing_coefficient: Optional[float] = None
    kama_efficiency_sensitivity: Optional[float] = None
    iv_delta_slope: Optional[float] = None
    soft_update_tau: Optional[float] = None
    max_margin_ratio: Optional[float] = None
    max_delta_abs: Optional[float] = None
    prior_strength_alpha: Optional[float] = None


class StrategyToggleRequest(BaseModel):
    id: str
    enabled: bool


class ExchangeKeysUpdate(BaseModel):
    exchange: str
    api_key: str
    secret: str
    passphrase: str


class ConfigUpdateRequest(BaseModel):
    redis_host: Optional[str] = None
    redis_port: Optional[int] = None
    redis_password: Optional[str] = None
    exchange_api_keys: Optional[ExchangeKeysUpdate] = None
    data_density: Optional[str] = None
    contrast_level: Optional[str] = None
    audio_alerts: Optional[bool] = None


class LoginRequest(BaseModel):
    username: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class VerifyKeysRequest(BaseModel):
    api_key: str
    secret: str
    passphrase: str
    sandbox: bool = False


def _error_response(code: str, message: str, detail: str = "", status_code: int = 400):
    raise HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message, "detail": detail},
    )


_PUBLIC_PATHS = frozenset({
    "/api/v1/health",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/metrics",
    "/docs",
    "/openapi.json",
    "/redoc",
})

_auth_service = AuthService()
_security = HTTPBearer(auto_error=False)
_rate_limit_store: Dict[str, List[float]] = {}
_RATE_LIMIT_WINDOW = 60.0
_RATE_LIMIT_MAX_REQUESTS = 120


class _ConnectionManager:
    def __init__(self) -> None:
        self._active: Set[WebSocket] = set()

    async def add(self, ws: WebSocket) -> None:
        self._active.add(ws)

    def remove(self, ws: WebSocket) -> None:
        self._active.discard(ws)

    async def broadcast(self, message: dict) -> None:
        dead: List[WebSocket] = []
        for ws in self._active:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._active.discard(ws)

    @property
    def count(self) -> int:
        return len(self._active)


manager = _ConnectionManager()

_redis: Optional[aioredis.Redis] = None
_redis_pubsub: Optional[aioredis.client.PubSub] = None
_listener_task: Optional[asyncio.Task] = None
_start_time = time.time()
_strategy_agents: List[Dict[str, Any]] = [
    {"id": "vertical_spread", "name": "VERTICAL SPREAD", "enabled": True, "condition": "chop / bull_trend, IVR 30-70"},
    {"id": "calendar_spread", "name": "CALENDAR SPREAD", "enabled": True, "condition": "chop, term structure steep"},
    {"id": "ratio_spread", "name": "RATIO SPREAD", "enabled": False, "condition": "bull_trend, skew > 5%"},
    {"id": "doom_hedge", "name": "DOOM HEDGE", "enabled": True, "condition": "panic, delta < 0.02, DTE > 180"},
]
_live_config: Dict[str, Any] = {
    "redis_host": "localhost",
    "redis_port": 6379,
    "redis_password": None,
    "exchange_api_keys": {"okx": {"configured": False, "verified": False}},
    "data_density": "high",
    "contrast_level": "deep",
    "audio_alerts": False,
}

app = FastAPI(title="AVV 3.0 API Gateway", version="3.0.0")


@app.exception_handler(HTTPException)
async def unified_http_exception_handler(request, exc):
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail:
        return JSONResponse(status_code=exc.status_code, content=detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": f"HTTP_{exc.status_code}", "message": str(detail), "detail": ""},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_redis_available: bool = False
_redis_last_fail: float = 0.0
_redis_retry_interval: float = 30.0


async def _get_redis() -> Optional[aioredis.Redis]:
    global _redis, _redis_available, _redis_last_fail
    if _redis_available and _redis is not None:
        return _redis
    now = time.time()
    if not _redis_available and (now - _redis_last_fail) < _redis_retry_interval:
        return None
    redis_host = os.getenv("AVV_REDIS_HOST", "localhost")
    redis_port = int(os.getenv("AVV_REDIS_PORT", "6379"))
    redis_db = int(os.getenv("AVV_REDIS_DB", "0"))
    redis_password = os.getenv("AVV_REDIS_PASSWORD") or None
    _redis = aioredis.Redis(
        host=redis_host,
        port=redis_port,
        db=redis_db,
        password=redis_password,
        socket_connect_timeout=2,
        socket_timeout=2,
        decode_responses=True,
        protocol=2,
    )
    try:
        await asyncio.wait_for(_redis.ping(), timeout=3.0)
        _redis_available = True
        logger.info("api_gateway.redis_connected", host=redis_host, port=redis_port)
        return _redis
    except Exception as exc:
        _redis_available = False
        _redis_last_fail = time.time()
        logger.warning("api_gateway.redis_unavailable", error=str(exc))
        try:
            await _redis.aclose()
        except Exception:
            pass
        _redis = None
        return None


async def _redis_listener() -> None:
    global _redis_pubsub
    try:
        r = await _get_redis()
        if r is None:
            logger.warning("api_gateway.redis_listener_no_redis")
            return
        _redis_pubsub = r.pubsub()
        patterns = list(REDIS_CHANNELS)
        await _redis_pubsub.psubscribe(*patterns)
        logger.info("api_gateway.redis_listener_started", patterns=patterns)
        while True:
            try:
                message = await _redis_pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=1.0
                )
                if message and message.get("type") in ("message", "pmessage"):
                    channel = message.get("channel", "")
                    if isinstance(channel, bytes):
                        channel = channel.decode("utf-8")
                    data = message.get("data", "")
                    if isinstance(data, bytes):
                        data = data.decode("utf-8")
                    try:
                        parsed = json.loads(data)
                    except (json.JSONDecodeError, TypeError):
                        parsed = {"raw": data}
                    payload = parsed.get("payload", parsed)
                    await manager.broadcast({"channel": channel, "payload": payload})
            except aioredis.ConnectionError:
                logger.warning("api_gateway.redis_listener_connection_lost")
                break
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("api_gateway.redis_listener_error", error=str(exc))
                await asyncio.sleep(1)
    except Exception as exc:
        logger.error("api_gateway.redis_listener_fatal", error=str(exc))
    finally:
        if _redis_pubsub:
            try:
                await _redis_pubsub.unsubscribe()
                await _redis_pubsub.aclose()
            except Exception:
                pass
            _redis_pubsub = None


@app.on_event("startup")
async def on_startup() -> None:
    global _listener_task, _start_time, _live_config
    _start_time = time.time()
    _listener_task = asyncio.create_task(_redis_listener())

    settings_path = SETTINGS_PATH
    if settings_path.exists():
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
            redis_cfg = raw.get("redis", {})
            _live_config["redis_host"] = redis_cfg.get("host", "localhost")
            _live_config["redis_port"] = redis_cfg.get("port", 6379)
            _live_config["redis_password"] = redis_cfg.get("password")
        except Exception as exc:
            logger.warning("api_gateway.settings_load_failed", error=str(exc))

    _auth_service.register_user("admin", os.getenv("AVV_ADMIN_PASSWORD", "admin"))

    logger.info("api_gateway.started", port=8000)


@app.on_event("shutdown")
async def on_shutdown() -> None:
    global _listener_task, _redis
    if _listener_task and not _listener_task.done():
        _listener_task.cancel()
        try:
            await asyncio.wait_for(_listener_task, timeout=5.0)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass
        _listener_task = None
    if _redis:
        try:
            await _redis.aclose()
        except Exception:
            pass
        _redis = None
    logger.info("api_gateway.stopped")


# ─── REST API Endpoints ───────────────────────────────────────────


@app.get("/api/v1/health")
async def health_check():
    r = await _get_redis()
    redis_ok = False
    if r:
        try:
            redis_ok = await asyncio.wait_for(r.ping(), timeout=2.0)
        except Exception:
            redis_ok = False
    return {"status": "ok", "redis": "connected" if redis_ok else "disconnected"}


@app.get("/api/v1/status")
async def get_status():
    uptime_s = time.time() - _start_time
    hours, remainder = divmod(int(uptime_s), 3600)
    minutes, seconds = divmod(remainder, 60)
    uptime_str = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    r = await _get_redis()
    redis_ok = False
    if r:
        try:
            redis_ok = await asyncio.wait_for(r.ping(), timeout=2.0)
        except Exception:
            pass

    services = {
        "data_ingestion": False,
        "hmm_engine": False,
        "rl_optimizer": False,
        "redis_bus": redis_ok,
    }

    if r:
        try:
            l1_raw = await asyncio.wait_for(r.get("hmm:market_data"), timeout=2.0)
            if l1_raw:
                services["data_ingestion"] = True
        except Exception:
            pass
        try:
            l2_raw = await asyncio.wait_for(r.get("hmm:regime"), timeout=2.0)
            if l2_raw:
                services["hmm_engine"] = True
        except Exception:
            pass
        try:
            l5_raw = await asyncio.wait_for(r.get("rl:params"), timeout=2.0)
            if l5_raw:
                services["rl_optimizer"] = True
        except Exception:
            pass

    kernel = "ONLINE"
    if not any(services.values()):
        kernel = "OFFLINE"
    elif not all(services.values()):
        kernel = "DEGRADED"

    import psutil
    mem = psutil.virtual_memory()

    return {
        "build": "AVV 3.0.0",
        "kernel_status": kernel,
        "uptime": uptime_str,
        "memory_usage": f"{mem.percent:.1f}%",
        "services": services,
    }


@app.get("/api/v1/hmm/state")
async def get_hmm_state():
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("hmm:regime"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                payload = data.get("payload", data) if isinstance(data, dict) else data
                probs = payload.get("probabilities", {})
                if isinstance(probs, dict):
                    p = probs
                else:
                    p = {}
                return {
                    "probabilities": {
                        "panic": p.get("p_panic", 0.25),
                        "bull_trend": p.get("p_bull_trend", 0.25),
                        "chop": p.get("p_chop", 0.25),
                        "bubble": p.get("p_bubble", 0.25),
                    },
                    "current_regime": payload.get("current_regime", "chop"),
                    "confidence": payload.get("confidence", 0.0),
                    "timestamp": payload.get("timestamp", time.time()),
                }
        except Exception as exc:
            logger.warning("api_gateway.hmm_state_error", error=str(exc))
    return {
        "probabilities": {"panic": 0.25, "bull_trend": 0.25, "chop": 0.25, "bubble": 0.25},
        "current_regime": "chop",
        "confidence": 0.0,
        "timestamp": time.time(),
    }


@app.get("/api/v1/greeks")
async def get_greeks():
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("strategy:greeks"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                payload = data.get("payload", data) if isinstance(data, dict) else data
                if isinstance(payload, dict) and payload:
                    return payload
        except Exception as exc:
            logger.warning("api_gateway.greeks_redis_error", error=str(exc))
    return {}


@app.get("/api/v1/option-chain")
async def get_option_chain():
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("strategy:option_chain"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                payload = data.get("payload", data) if isinstance(data, dict) else data
                if isinstance(payload, list) and payload:
                    return payload
        except Exception as exc:
            logger.warning("api_gateway.option_chain_redis_error", error=str(exc))
    return []


@app.get("/api/v1/risk")
async def get_risk():
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("rl:params"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                payload = data.get("payload", data) if isinstance(data, dict) else data
                return {
                    "margin_ratio": payload.get("max_margin_ratio", 0.15) * 0.6,
                    "margin_ratio_max": payload.get("max_margin_ratio", 0.15),
                    "net_delta": payload.get("max_delta_abs", 0.30) * 0.4,
                    "net_delta_max": payload.get("max_delta_abs", 0.30),
                    "timestamp": time.time(),
                }
        except Exception as exc:
            logger.warning("api_gateway.risk_error", error=str(exc))
    return {
        "margin_ratio": 0.09,
        "margin_ratio_max": 0.15,
        "net_delta": 0.12,
        "net_delta_max": 0.30,
        "timestamp": time.time(),
    }


@app.get("/api/v1/positions")
async def get_positions():
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("execution:positions"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                payload = data.get("payload", data) if isinstance(data, dict) else data
                if isinstance(payload, dict):
                    positions = payload.get("positions", {})
                    result = []
                    for symbol, pos_data in positions.items():
                        if isinstance(pos_data, dict):
                            result.append(pos_data)
                    return result
                return payload if isinstance(payload, list) else []
        except Exception as exc:
            logger.warning("api_gateway.positions_redis_error", error=str(exc))
    return []


@app.get("/api/v1/config")
async def get_config():
    return _live_config


@app.put("/api/v1/config")
async def update_config(config: ConfigUpdateRequest):
    update = config.model_dump(exclude_none=True)
    if "exchange_api_keys" in update:
        keys = update.pop("exchange_api_keys")
        if keys and isinstance(keys, dict):
            try:
                from src.infrastructure.secret_store import EncryptedFileStore
                store = EncryptedFileStore()
                exchange_name = keys.get("exchange", "okx")
                store.set_exchange_credentials(
                    exchange=exchange_name,
                    api_key=keys.get("api_key", ""),
                    secret=keys.get("secret", ""),
                    passphrase=keys.get("passphrase", ""),
                )
                _live_config["exchange_api_keys"][exchange_name] = {
                    "configured": bool(keys.get("api_key")),
                    "verified": True,
                }
                logger.info("api_gateway.exchange_keys_encrypted")
            except Exception as exc:
                logger.error("api_gateway.key_encryption_failed", error=str(exc))
    _live_config.update(update)
    return _live_config


@app.post("/api/v1/start")
async def start_system():
    r = await _get_redis()
    if r:
        try:
            await asyncio.wait_for(
                r.publish("system:start", json.dumps({"action": "start", "timestamp": time.time()})),
                timeout=2.0,
            )
            logger.info("api_gateway.start_signal_published")
            return {"ok": True, "signal": "system:start"}
        except Exception as exc:
            logger.error("api_gateway.start_publish_failed", error=str(exc))
            return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "redis unavailable"}


@app.get("/api/v1/config/rl")
async def get_rl_config():
    path = RL_PARAMS_PATH
    if not path.exists():
        return {"error": "rl_params.json not found", "path": str(path)}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        return {"error": str(exc)}


@app.post("/api/v1/config/rl")
async def update_rl_config(params: RlConfigUpdate):
    update = params.model_dump(exclude_none=True)
    if not update:
        return {"error": "no fields provided"}

    path = RL_PARAMS_PATH
    current = {}
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                current = json.load(f)
        except Exception:
            current = {}

    current.update(update)
    current["timestamp"] = time.time()

    try:
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=str(path.parent), suffix=".tmp", prefix="rl_params_"
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(current, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, str(path))
        except Exception:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
            raise
    except Exception as exc:
        logger.error("api_gateway.rl_config_write_failed", error=str(exc))
        return {"error": str(exc)}

    r = await _get_redis()
    if r:
        try:
            await asyncio.wait_for(
                r.publish("system:reload", json.dumps({"action": "rl_params_updated", "timestamp": time.time()})),
                timeout=2.0,
            )
        except Exception as exc:
            logger.warning("api_gateway.redis_publish_failed", error=str(exc))

    logger.info("api_gateway.rl_config_updated", fields=list(update.keys()))
    return current


@app.get("/api/v1/config/risk")
async def get_risk_config():
    path = SETTINGS_PATH
    if not path.exists():
        return {"error": "settings.yaml not found"}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        risk_sections = {}
        for key in ("strategy", "execution", "doom_hedge", "rl"):
            if key in raw:
                risk_sections[key] = raw[key]
        return risk_sections
    except Exception as exc:
        return {"error": str(exc)}


@app.post("/api/v1/kill-switch")
async def kill_switch():
    r = await _get_redis()
    if r:
        try:
            await asyncio.wait_for(
                r.publish("system:kill_switch", json.dumps({"action": "kill", "timestamp": time.time()})),
                timeout=2.0,
            )
        except Exception:
            pass
    return {"ok": True}


@app.post("/api/v1/rl/params")
async def update_rl_params(params: RlConfigUpdate):
    return await update_rl_config(params)


@app.post("/api/v1/strategy/toggle")
async def toggle_strategy(req: StrategyToggleRequest):
    for agent in _strategy_agents:
        if agent["id"] == req.id:
            agent["enabled"] = req.enabled
            break
    return {"ok": True}


@app.get("/api/v1/strategy/agents")
async def get_strategy_agents():
    return _strategy_agents


@app.post("/api/v1/config/verify-keys")
async def verify_keys(req: VerifyKeysRequest):
    try:
        from src.layer1_ingestion.okx_adapter import OKXAdapter
        adapter = OKXAdapter(
            api_key=req.api_key,
            secret=req.secret,
            passphrase=req.passphrase,
            sandbox=req.sandbox,
        )
        result = await asyncio.wait_for(adapter.get_account_config(), timeout=10.0)
        if result:
            return {"valid": True, "error": None}
        return {"valid": False, "error": "验证失败：无法获取账户配置"}
    except ImportError:
        return {"valid": False, "error": "OKX适配器未安装"}
    except Exception as exc:
        err_msg = str(exc)
        if "51002" in err_msg:
            return {"valid": False, "error": "API Key无效"}
        if "51003" in err_msg:
            return {"valid": False, "error": "签名验证失败"}
        return {"valid": False, "error": f"验证失败：{err_msg}"}


@app.get("/api/v1/config/keys-status")
async def keys_status():
    try:
        from src.infrastructure.secret_store import EncryptedFileStore
        store = EncryptedFileStore()
        creds = store.get_exchange_credentials("okx")
        configured = bool(creds.get("api_key"))
        verified = store.get("okx.verified") == "true"
        return {"configured": configured, "verified": verified, "exchange": "okx"}
    except Exception:
        return {"configured": False, "verified": False, "exchange": "okx"}


@app.get("/api/v1/audit/logs")
async def query_audit_logs(
    start_ts: Optional[float] = None,
    end_ts: Optional[float] = None,
    module: Optional[str] = None,
    limit: int = 100,
):
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("audit:logs"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                return data if isinstance(data, list) else []
        except Exception as exc:
            logger.warning("api_gateway.audit_logs_redis_error", error=str(exc))
    return []


@app.get("/api/v1/audit/logs/export")
async def export_audit_logs(
    start_ts: Optional[float] = None,
    end_ts: Optional[float] = None,
    module: Optional[str] = None,
):
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("audit:logs"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                return data if isinstance(data, list) else []
        except Exception as exc:
            logger.warning("api_gateway.audit_logs_export_error", error=str(exc))
    return []


@app.get("/api/v1/startup/status")
async def get_startup_status():
    r = await _get_redis()
    if r:
        try:
            raw = await asyncio.wait_for(r.get("startup:status"), timeout=2.0)
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                payload = data.get("payload", data) if isinstance(data, dict) else data
                return payload
        except Exception as exc:
            logger.warning("api_gateway.startup_status_error", error=str(exc))
    return {"all_passed": False, "degraded_mode": True, "steps": [], "timestamp": 0}


# ─── Auth Endpoints ────────────────────────────────────────────────


@app.post("/api/v1/auth/login")
async def login(req: LoginRequest):
    token = _auth_service.authenticate(req.username, req.password)
    if token is None:
        _error_response("INVALID_CREDENTIALS", "用户名或密码错误", "Authentication failed", 401)
    metrics_registry.inc_counter("auth_login_total", labels={"status": "success"})
    return {
        "access_token": token.access_token,
        "refresh_token": token.refresh_token,
        "token_type": token.token_type,
        "expires_in": token.expires_in,
        "must_change_password": token.must_change_password,
        "role": getattr(token, "role", "admin"),
    }


@app.post("/api/v1/auth/refresh")
async def refresh_token(req: RefreshRequest):
    token = _auth_service.refresh_access_token(req.refresh_token)
    if token is None:
        _error_response("TOKEN_EXPIRED", "登录已过期", "Refresh token invalid or expired", 401)
    return {
        "access_token": token.access_token,
        "refresh_token": token.refresh_token,
        "token_type": token.token_type,
        "expires_in": token.expires_in,
    }


@app.post("/api/v1/auth/logout")
async def logout(credentials: HTTPAuthorizationCredentials = Depends(_security)):
    if credentials:
        _auth_service.revoke_token(credentials.credentials)
    return {"ok": True}


@app.post("/api/v1/auth/change-password")
async def change_password(req: ChangePasswordRequest, credentials: HTTPAuthorizationCredentials = Depends(_security)):
    if credentials is None:
        _error_response("TOKEN_EXPIRED", "登录已过期", "No credentials provided", 401)
    username = _auth_service.validate_token(credentials.credentials)
    if username is None:
        _error_response("TOKEN_EXPIRED", "登录已过期", "Token invalid or expired", 401)
    if len(req.new_password) < 8:
        _error_response("WEAK_PASSWORD", "密码强度不足", "New password must be at least 8 characters", 400)
    if req.new_password == "admin":
        _error_response("WEAK_PASSWORD", "密码强度不足", "New password cannot be default password", 400)
    success = _auth_service.change_password(username, req.old_password, req.new_password)
    if not success:
        _error_response("INVALID_CREDENTIALS", "旧密码错误", "Old password verification failed", 400)
    try:
        from src.infrastructure.secret_store import EncryptedFileStore
        store = EncryptedFileStore()
        store.set("password_changed", "true")
    except Exception as exc:
        logger.warning("api_gateway.password_changed_flag_failed", error=str(exc))
    return {"ok": True}


async def _check_auth(credentials: HTTPAuthorizationCredentials = Depends(_security)) -> Optional[str]:
    if credentials is None:
        return None
    return _auth_service.validate_token(credentials.credentials)


@app.middleware("http")
async def auth_and_rate_limit_middleware(request, call_next):
    path = request.url.path
    metrics_registry.inc_counter("http_requests_total", labels={"path": path, "method": request.method})

    if path in _PUBLIC_PATHS:
        response = await call_next(request)
        return response

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        username = _auth_service.validate_token(token)
        if username is None:
            metrics_registry.inc_counter("auth_failures_total")
            return JSONResponse(
                status_code=401,
                content={"code": "TOKEN_EXPIRED", "message": "登录已过期", "detail": "Invalid or expired token"},
            )
    else:
        return JSONResponse(
            status_code=401,
            content={"code": "AUTH_REQUIRED", "message": "请先登录", "detail": "Authorization header required"},
        )

    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    requests = _rate_limit_store.get(client_ip, [])
    requests = [t for t in requests if now - t < _RATE_LIMIT_WINDOW]
    if len(requests) >= _RATE_LIMIT_MAX_REQUESTS:
        metrics_registry.inc_counter("rate_limit_rejections_total")
        return JSONResponse(
            status_code=429,
            content={"code": "RATE_LIMITED", "message": "请求过于频繁", "detail": "Rate limit exceeded"},
        )
    requests.append(now)
    _rate_limit_store[client_ip] = requests

    start = time.time()
    response = await call_next(request)
    elapsed = time.time() - start
    metrics_registry.observe_histogram("http_request_duration_seconds", elapsed, labels={"path": path})
    return response


# ─── Metrics Endpoint ─────────────────────────────────────────────


@app.get("/metrics")
async def get_metrics():
    from starlette.responses import PlainTextResponse
    return PlainTextResponse(metrics_registry.format_prometheus(), media_type="text/plain; version=0.0.4")


@app.get("/api/v1/metrics")
async def get_metrics_json():
    return metrics_registry.collect()


# ─── WebSocket Endpoint ───────────────────────────────────────────


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    token = ws.query_params.get("token")
    if not token:
        await ws.close(code=4401)
        return
    username = _auth_service.validate_token(token)
    if username is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    await manager.add(ws)
    logger.info("api_gateway.ws_client_connected", total=manager.count)
    try:
        while True:
            data = await ws.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await ws.send_json({"type": "pong"})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        manager.remove(ws)
        logger.info("api_gateway.ws_client_disconnected", total=manager.count)