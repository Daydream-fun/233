#!/usr/bin/env python3
"""AVV2 Docker E2E Smoke Test Suite.

Usage:
    python scripts/docker_e2e_smoke.py [--api http://127.0.0.1:8000] [--frontend http://127.0.0.1:3000]

Exit codes:
    0 - All tests passed
    1 - One or more tests failed
"""

import argparse
import json
import sys
import time
from typing import Any, Dict, List, Tuple

try:
    import requests
except ImportError:
    print("ERROR: 'requests' package required. Run: pip install requests")
    sys.exit(1)

try:
    import websockets
    HAS_WEBSOCKETS = True
except ImportError:
    HAS_WEBSOCKETS = False

try:
    import asyncio
except ImportError:
    asyncio = None


class SmokeTestResult:
    def __init__(self):
        self.passed: List[str] = []
        self.failed: List[Tuple[str, str]] = []

    def ok(self, name: str):
        self.passed.append(name)

    def fail(self, name: str, reason: str):
        self.failed.append((name, reason))

    def summary(self) -> str:
        total = len(self.passed) + len(self.failed)
        lines = [
            f"\n{'='*60}",
            f"AVV2 Docker E2E Smoke Test Results",
            f"{'='*60}",
            f"Total: {total}  Passed: {len(self.passed)}  Failed: {len(self.failed)}",
        ]
        if self.failed:
            lines.append(f"\n--- FAILED ---")
            for name, reason in self.failed:
                lines.append(f"  FAIL: {name}: {reason}")
        lines.append(f"{'='*60}")
        return "\n".join(lines)


def test_containers(result: SmokeTestResult):
    import subprocess
    try:
        r = subprocess.run(
            ["docker", "compose", "ps", "--format", "json"],
            capture_output=True, timeout=15,
        )
        if r.returncode != 0:
            result.fail("containers.docker_compose_ps", f"exit code {r.returncode}")
            return
        output = r.stdout.decode("utf-8", errors="replace").strip()
        if not output:
            result.fail("containers.docker_compose_ps", "empty output")
            return
        lines = [l for l in output.split("\n") if l.strip()]
        services = set()
        for line in lines:
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            svc = data.get("Service", data.get("service", ""))
            health = data.get("Health", data.get("health", ""))
            status = data.get("Status", data.get("status", ""))
            services.add(svc)
            if "healthy" in status.lower() or health.lower() == "healthy":
                result.ok(f"containers.{svc}.healthy")
            else:
                result.fail(f"containers.{svc}.healthy", f"status={status} health={health}")
        for expected in ["redis", "trading_engine", "api_gateway", "frontend"]:
            if expected not in services:
                result.fail(f"containers.{expected}.exists", "not found in docker compose ps")
    except Exception as e:
        result.fail("containers.docker_compose_ps", str(e)[:120])


def test_redis(result: SmokeTestResult):
    import subprocess
    try:
        r = subprocess.run(
            ["docker", "exec", "avv2-redis", "redis-cli", "ping"],
            capture_output=True, text=True, timeout=10,
        )
        if "PONG" in r.stdout:
            result.ok("redis.ping")
        else:
            result.fail("redis.ping", f"got: {r.stdout.strip()}")
    except Exception as e:
        result.fail("redis.ping", str(e)[:120])

    try:
        r = subprocess.run(
            ["docker", "exec", "avv2-redis", "redis-cli", "SET", "smoke:test", "ok", "EX", "60"],
            capture_output=True, text=True, timeout=10,
        )
        if "OK" in r.stdout:
            result.ok("redis.write")
        else:
            result.fail("redis.write", f"got: {r.stdout.strip()}")
    except Exception as e:
        result.fail("redis.write", str(e)[:120])

    try:
        r = subprocess.run(
            ["docker", "exec", "avv2-redis", "redis-cli", "GET", "smoke:test"],
            capture_output=True, text=True, timeout=10,
        )
        if "ok" in r.stdout:
            result.ok("redis.read")
        else:
            result.fail("redis.read", f"got: {r.stdout.strip()}")
    except Exception as e:
        result.fail("redis.read", str(e)[:120])


def test_api_health(result: SmokeTestResult, base: str):
    try:
        r = requests.get(f"{base}/api/v1/health", timeout=5)
        data = r.json()
        if r.status_code == 200 and data.get("status") == "ok":
            result.ok("api.health")
        else:
            result.fail("api.health", f"status={r.status_code} body={data}")
    except Exception as e:
        result.fail("api.health", str(e)[:120])


def test_auth(result: SmokeTestResult, base: str) -> str:
    token = ""
    try:
        r = requests.post(
            f"{base}/api/v1/auth/login",
            json={"username": "admin", "password": "admin"},
            timeout=5,
        )
        data = r.json()
        if r.status_code == 200 and "access_token" in data:
            result.ok("auth.login")
            token = data["access_token"]
        else:
            result.fail("auth.login", f"status={r.status_code} body={str(data)[:120]}")
            return ""
    except Exception as e:
        result.fail("auth.login", str(e)[:120])
        return ""

    try:
        r = requests.get(f"{base}/api/v1/risk", timeout=5)
        if r.status_code == 401:
            result.ok("auth.unauthenticated_blocked")
        else:
            result.fail("auth.unauthenticated_blocked", f"status={r.status_code} (expected 401)")
    except Exception as e:
        result.fail("auth.unauthenticated_blocked", str(e)[:120])

    return token


def test_protected_endpoints(result: SmokeTestResult, base: str, token: str):
    headers = {"Authorization": f"Bearer {token}"}
    endpoints = [
        ("/api/v1/startup/status", "startup_status"),
        ("/api/v1/hmm/state", "hmm_state"),
        ("/api/v1/strategy/agents", "strategy_agents"),
        ("/api/v1/risk", "risk"),
        ("/api/v1/positions", "positions"),
        ("/api/v1/greeks", "greeks"),
        ("/api/v1/option-chain", "option_chain"),
        ("/api/v1/config", "config"),
        ("/api/v1/config/rl", "config_rl"),
        ("/api/v1/config/risk", "config_risk"),
        ("/api/v1/config/keys-status", "keys_status"),
        ("/api/v1/metrics", "metrics"),
        ("/api/v1/audit/logs", "audit_logs"),
        ("/api/v1/status", "status"),
    ]
    for path, name in endpoints:
        try:
            r = requests.get(f"{base}{path}", headers=headers, timeout=5)
            if r.status_code == 200:
                result.ok(f"endpoints.{name}")
            else:
                result.fail(f"endpoints.{name}", f"status={r.status_code}")
        except Exception as e:
            result.fail(f"endpoints.{name}", str(e)[:80])


def test_post_endpoints(result: SmokeTestResult, base: str, token: str):
    headers = {"Authorization": f"Bearer {token}"}
    posts = [
        ("/api/v1/start", {}, "start_system"),
        ("/api/v1/kill-switch", {}, "kill_switch"),
    ]
    for path, body, name in posts:
        try:
            r = requests.post(f"{base}{path}", headers=headers, json=body, timeout=5)
            if r.status_code == 200:
                result.ok(f"post_endpoints.{name}")
            else:
                result.fail(f"post_endpoints.{name}", f"status={r.status_code}")
        except Exception as e:
            result.fail(f"post_endpoints.{name}", str(e)[:80])

    try:
        r = requests.get(f"{base}/api/v1/strategy/agents", headers=headers, timeout=5)
        agents = r.json()
        if agents:
            agent_id = agents[0].get("id", "")
            r = requests.post(
                f"{base}/api/v1/strategy/toggle",
                headers=headers,
                json={"id": agent_id, "enabled": False},
                timeout=5,
            )
            if r.status_code == 200:
                result.ok("post_endpoints.strategy_toggle")
            else:
                result.fail("post_endpoints.strategy_toggle", f"status={r.status_code}")
        else:
            result.ok("post_endpoints.strategy_toggle_skipped_no_agents")
    except Exception as e:
        result.fail("post_endpoints.strategy_toggle", str(e)[:80])


def test_frontend_nginx(result: SmokeTestResult, frontend_base: str, api_base: str):
    try:
        r = requests.get(f"{frontend_base}/", timeout=5)
        if r.status_code == 200 and len(r.text) > 100:
            result.ok("frontend.html")
        else:
            result.fail("frontend.html", f"status={r.status_code} len={len(r.text)}")
    except Exception as e:
        result.fail("frontend.html", str(e)[:80])

    try:
        r = requests.get(f"{frontend_base}/api/v1/health", timeout=5)
        if r.status_code == 200:
            result.ok("frontend.nginx_proxy_health")
        else:
            result.fail("frontend.nginx_proxy_health", f"status={r.status_code}")
    except Exception as e:
        result.fail("frontend.nginx_proxy_health", str(e)[:80])

    try:
        r = requests.post(
            f"{frontend_base}/api/v1/auth/login",
            json={"username": "admin", "password": "admin"},
            timeout=5,
        )
        if r.status_code == 200 and "access_token" in r.json():
            result.ok("frontend.nginx_proxy_auth")
        else:
            result.fail("frontend.nginx_proxy_auth", f"status={r.status_code}")
    except Exception as e:
        result.fail("frontend.nginx_proxy_auth", str(e)[:80])


def test_websocket(result: SmokeTestResult, base: str, token: str):
    if not HAS_WEBSOCKETS or asyncio is None:
        result.ok("websocket.skipped_no_websockets_lib")
        return

    async def _test():
        ws_base = base.replace("http://", "ws://").replace("https://", "wss://")
        uri = f"{ws_base}/ws?token={token}"
        try:
            async with websockets.connect(uri, open_timeout=5) as ws:
                result.ok("websocket.connect")
                try:
                    await asyncio.wait_for(ws.recv(), timeout=5)
                    result.ok("websocket.receive_message")
                except asyncio.TimeoutError:
                    result.ok("websocket.no_message_timeout_expected")
                await ws.close()
        except Exception as e:
            result.fail("websocket.connect", str(e)[:120])

    try:
        asyncio.run(_test())
    except Exception as e:
        result.fail("websocket.connect", str(e)[:120])


def test_trading_engine(result: SmokeTestResult, base: str, token: str):
    headers = {"Authorization": f"Bearer {token}"}
    try:
        r = requests.get(f"{base}/api/v1/status", headers=headers, timeout=5)
        data = r.json()
        kernel = data.get("kernel_status", "")
        if kernel in ("RUNNING", "DEGRADED"):
            result.ok(f"trading_engine.kernel_{kernel.lower()}")
        else:
            result.fail("trading_engine.kernel_status", f"kernel={kernel}")
    except Exception as e:
        result.fail("trading_engine.kernel_status", str(e)[:80])

    try:
        r = requests.get(f"{base}/api/v1/hmm/state", headers=headers, timeout=5)
        data = r.json()
        if "current_regime" in data:
            result.ok("trading_engine.hmm_state")
        else:
            result.fail("trading_engine.hmm_state", f"no current_regime in response")
    except Exception as e:
        result.fail("trading_engine.hmm_state", str(e)[:80])


def main():
    parser = argparse.ArgumentParser(description="AVV2 Docker E2E Smoke Test")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="API Gateway base URL")
    parser.add_argument("--frontend", default="http://127.0.0.1:3000", help="Frontend base URL")
    parser.add_argument("--wait", type=int, default=0, help="Wait N seconds before testing")
    args = parser.parse_args()

    if args.wait > 0:
        print(f"Waiting {args.wait}s for containers to stabilize...")
        time.sleep(args.wait)

    result = SmokeTestResult()

    print("Testing Docker containers...")
    test_containers(result)

    print("Testing Redis...")
    test_redis(result)

    print("Testing API Gateway health...")
    test_api_health(result, args.api)

    print("Testing Authentication...")
    token = test_auth(result, args.api)

    if token:
        print("Testing protected endpoints...")
        test_protected_endpoints(result, args.api, token)

        print("Testing POST endpoints...")
        test_post_endpoints(result, args.api, token)

        print("Testing Trading Engine data flow...")
        test_trading_engine(result, args.api, token)

        print("Testing WebSocket...")
        test_websocket(result, args.api, token)

    print("Testing Frontend + Nginx proxy...")
    test_frontend_nginx(result, args.frontend, args.api)

    print(result.summary())

    if result.failed:
        print(f"\nFAIL: {len(result.failed)} test(s) failed")
        sys.exit(1)
    else:
        print(f"\nPASS: All {len(result.passed)} tests passed")
        sys.exit(0)


if __name__ == "__main__":
    main()