import type { SystemStatus, HmmState, GreeksVectorized, OptionQuote, RiskData, SystemConfig, RlParams, PositionData, AuditLogEntry, RiskConfig, StrategyAgent, MetricsData } from "../types";
import { useAuthStore } from "../stores/authStore";
import { mapErrorCode } from "../utils/ErrorCodeMapper";
import i18n from "../i18n";

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000/api/v1";


class AppError extends Error {
  code: string;
  detail: string;
  constructor(code: string, message: string, detail: string) {
    super(message);
    this.code = code;
    this.detail = detail;
  }
}

let _isRefreshing = false;
let _refreshPromise: Promise<boolean> | null = null;

async function _doRefresh(): Promise<boolean> {
  const refreshToken = useAuthStore.getState().refreshToken;
  if (!refreshToken) return false;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    useAuthStore.getState().setTokens(data.access_token, data.refresh_token, false);
    return true;
  } catch {
    return false;
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = useAuthStore.getState().accessToken;
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: { ...headers, ...(options?.headers as Record<string, string>) },
  });

  if (res.status === 401 && token && !path.startsWith("/auth/")) {
    if (!_isRefreshing) {
      _isRefreshing = true;
      _refreshPromise = _doRefresh().finally(() => {
        _isRefreshing = false;
        _refreshPromise = null;
      });
    }
    const refreshed = await (_refreshPromise ?? _doRefresh());
    if (refreshed) {
      const newToken = useAuthStore.getState().accessToken!;
      headers["Authorization"] = `Bearer ${newToken}`;
      const retryRes = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers: { ...headers, ...(options?.headers as Record<string, string>) },
      });
      if (retryRes.ok) return retryRes.json();
    }
    useAuthStore.getState().clearTokens();
    window.location.href = "/login";
    throw new AppError("TOKEN_EXPIRED", i18n.t("errors:business.TOKEN_EXPIRED"), "");
  }

  if (!res.ok) {
    let code = "UNKNOWN";
    let message = "";
    let detail = "";
    try {
      const body = await res.json();
      code = body.code || String(body.detail || res.status);
      message = body.message || "";
      detail = body.detail || "";
    } catch {}
    const mapped = mapErrorCode(code, res.status);
    throw new AppError(code, message || mapped, detail);
  }

  return res.json();
}

interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  must_change_password?: boolean;
  role?: string;
}

interface VerifyKeysRequest {
  api_key: string;
  secret: string;
  passphrase: string;
  sandbox: boolean;
}

interface VerifyKeysResponse {
  valid: boolean;
  error: string | null;
}

interface KeysStatusResponse {
  configured: boolean;
  verified: boolean;
  exchange: string;
}

export const api = {
  getStatus: () => request<SystemStatus>("/status"),
  getHmmState: () => request<HmmState>("/hmm/state"),
  getGreeks: () => request<GreeksVectorized>("/greeks"),
  getOptionChain: () => request<OptionQuote[]>("/option-chain"),
  getRisk: () => request<RiskData>("/risk"),
  getPositions: () => request<PositionData[]>("/positions"),
  getConfig: () => request<SystemConfig>("/config"),
  updateConfig: (config: Partial<SystemConfig>) =>
    request<SystemConfig>("/config", {
      method: "PUT",
      body: JSON.stringify(config),
    }),
  killSwitch: () =>
    request<{ ok: boolean }>("/kill-switch", { method: "POST" }),
  updateRlParams: (params: Partial<RlParams>) =>
    request<RlParams>("/rl/params", {
      method: "POST",
      body: JSON.stringify(params),
    }),
  toggleStrategy: (id: string, enabled: boolean) =>
    request<{ ok: boolean }>("/strategy/toggle", {
      method: "POST",
      body: JSON.stringify({ id, enabled }),
    }),
  login: (username: string, password: string) =>
    request<LoginResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  refreshToken: (refresh: string) =>
    request<LoginResponse>("/auth/refresh", {
      method: "POST",
      body: JSON.stringify({ refresh_token: refresh }),
    }),
  logout: () =>
    request<{ ok: boolean }>("/auth/logout", { method: "POST" }),
  verifyKeys: (keys: VerifyKeysRequest) =>
    request<VerifyKeysResponse>("/config/verify-keys", {
      method: "POST",
      body: JSON.stringify(keys),
    }),
  getKeysStatus: () =>
    request<KeysStatusResponse>("/config/keys-status"),
  changePassword: (old_password: string, new_password: string) =>
    request<{ ok: boolean }>("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ old_password, new_password }),
    }),
  getAuditLogs: (params?: { start_ts?: number; end_ts?: number; module?: string }) =>
    request<AuditLogEntry[]>("/audit/logs" + (params ? `?${new URLSearchParams(params as any).toString()}` : "")),
  exportAuditLogs: () =>
    request<AuditLogEntry[]>("/audit/logs/export"),
  getStartupStatus: () =>
    request<any>("/startup/status"),
  startSystem: () =>
    request<{ ok: boolean; signal: string }>("/start", { method: "POST" }),
  getStrategyAgents: () =>
    request<StrategyAgent[]>("/strategy/agents"),
  getRiskConfig: () =>
    request<RiskConfig>("/config/risk"),
  getHealth: () =>
    request<{ status: string; redis: string }>("/health"),
  getMetrics: () =>
    request<MetricsData>("/metrics"),
};
