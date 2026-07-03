import { useTranslation } from "react-i18next";
import { useConfigStore } from "../../stores";
import { InsetInput } from "../../components/shared/InsetInput";
import { useState, useEffect } from "react";
import { api } from "../../api/client";
import { AddExchangeKeyModal } from "../../components/shared/AddExchangeKeyModal";
import { RiskConfigSection } from "../../components/shared/RiskConfigSection";
import { translateKernelStatus } from "../../utils/wsEnumTranslator";
import type { MetricsData } from "../../types";

export function SystemSettings() {
  const { t } = useTranslation("settings");
  const { t: tc } = useTranslation("common");
  const config = useConfigStore((s) => s.config);
  const status = useConfigStore((s) => s.status);
  const setConfig = useConfigStore((s) => s.setConfig);
  const [showAddKey, setShowAddKey] = useState(false);
  const [health, setHealth] = useState<{ status: string; redis: string } | null>(null);
  const [metrics, setMetrics] = useState<MetricsData | null>(null);

  useEffect(() => {
    api.getHealth().then(setHealth).catch(() => {});
    api.getMetrics().then(setMetrics).catch(() => {});
  }, []);

  const handleApply = () => {
    if (config) api.updateConfig(config).then((c) => setConfig(c)).catch(() => {});
  };

  const handleKeyVerified = () => {
    api.getConfig().then((c) => setConfig(c)).catch(() => {});
  };

  return (
    <div className="flex-1 p-4 md:p-6 lg:p-8 overflow-y-auto">
      <div className="max-w-6xl mx-auto flex flex-col gap-6">
        <header className="flex justify-between items-end border-b border-outline-variant pb-4 mb-2">
          <div>
            <h1 className="font-headline-sm text-headline-sm text-on-surface mb-1">{t("title")}</h1>
            <p className="font-data-sm text-data-sm text-on-surface-variant">{t("subtitle")}</p>
          </div>
          <div className="flex gap-3">
            <button className="px-4 py-2 border border-outline-variant text-on-surface font-data-sm text-data-sm hover:bg-surface-variant transition-colors">
              {t("discard_changes")}
            </button>
            <button
              onClick={handleApply}
              className="px-4 py-2 border border-primary-container text-primary-container font-data-sm text-data-sm hover:bg-primary-container hover:text-on-primary-container transition-colors"
            >
              {t("apply_config")}
            </button>
          </div>
        </header>

        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          <div className="xl:col-span-2 flex flex-col gap-6">
            <section className="bg-surface-container border border-outline-variant p-5 flex flex-col gap-5">
              <div className="flex items-center gap-2 border-b border-outline-variant pb-3">
                <span className="material-symbols-outlined text-[18px] text-on-surface-variant">api</span>
                <h2 className="font-data-md text-data-md font-bold text-on-surface uppercase tracking-wider">{t("network.title")}</h2>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-5">
                <InsetInput
                  label={t("network.redis_endpoint")}
                  value={config?.redis_host ? `redis://${config.redis_host}:${config?.redis_port ?? 6379}` : ""}
                  type="text"
                  onChange={() => {}}
                />
                <InsetInput
                  label={t("network.db_connection")}
                  value="postgres://admin:***@db-primary.internal:5432/quant_prod"
                  type="password"
                  onChange={() => {}}
                />
              </div>

              <div className="mt-2 border-t border-dashed border-outline-variant pt-4">
                <h3 className="font-label-xs text-label-xs text-on-surface-variant uppercase mb-3">{t("api_keys.title")}</h3>
                <div className="flex flex-col gap-3">
                  {config?.exchange_api_keys && Object.entries(config.exchange_api_keys).map(([exchange, keyStatus]) => (
                    <div key={exchange} className="flex items-center gap-4 bg-surface-container-lowest border border-outline-variant p-2">
                      <div className="w-20 font-data-sm text-data-sm text-on-surface opacity-80 pl-2">{exchange.toUpperCase()}</div>
                      <div className="flex-1 flex gap-3">
                        <span className={`font-data-sm text-data-sm ${(keyStatus as any)?.configured ? "text-secondary" : "text-kill"}`}>
                          {(keyStatus as any)?.configured ? `● ${tc("configured")}` : `○ ${tc("not_configured")}`}
                        </span>
                        <span className={`font-data-sm text-data-sm ${(keyStatus as any)?.verified ? "text-secondary" : "text-tertiary"}`}>
                          {(keyStatus as any)?.verified ? `● ${tc("verified")}` : `○ ${tc("not_verified")}`}
                        </span>
                      </div>
                    </div>
                  ))}
                  <button
                    onClick={() => setShowAddKey(true)}
                    className="w-full border border-dashed border-outline-variant py-2 flex items-center justify-center gap-2 hover:bg-surface-variant transition-colors text-on-surface-variant"
                  >
                    <span className="material-symbols-outlined text-[16px]">add</span>
                    <span className="font-data-sm text-data-sm">{t("api_keys.add_key")}</span>
                  </button>
                </div>
              </div>
            </section>

            <section className="bg-surface-container border border-outline-variant p-5 flex flex-col gap-5">
              <div className="flex items-center gap-2 border-b border-outline-variant pb-3">
                <span className="material-symbols-outlined text-[18px] text-on-surface-variant">tune</span>
                <h2 className="font-data-md text-data-md font-bold text-on-surface uppercase tracking-wider">{t("preferences.title")}</h2>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
                <div className="flex justify-between items-center">
                  <div>
                    <div className="font-data-sm text-data-sm text-on-surface">{t("preferences.data_density")}</div>
                    <div className="font-label-xs text-label-xs text-on-surface-variant mt-0.5">{t("preferences.data_density_desc")}</div>
                  </div>
                  <select className="w-32 font-data-sm text-data-sm py-1.5 px-2 bg-surface-container-lowest border-outline-variant text-on-surface">
                    <option value="high">{t("preferences.data_density_high")}</option>
                    <option value="normal">{t("preferences.data_density_normal")}</option>
                  </select>
                </div>
                <div className="flex justify-between items-center">
                  <div>
                    <div className="font-data-sm text-data-sm text-on-surface">{t("preferences.audio_alerts")}</div>
                    <div className="font-label-xs text-label-xs text-on-surface-variant mt-0.5">{t("preferences.audio_alerts_desc")}</div>
                  </div>
                  <input type="checkbox" defaultChecked className="w-4 h-4 accent-primary-container" />
                </div>
              </div>
            </section>

            <RiskConfigSection />
          </div>

          <div className="flex flex-col gap-6">
            <section className="bg-surface-container border border-outline-variant p-5 flex flex-col gap-0 h-full">
              <div className="flex items-center gap-2 border-b border-outline-variant pb-3 mb-4">
                <span className="material-symbols-outlined text-[18px] text-on-surface-variant">info</span>
                <h2 className="font-data-md text-data-md font-bold text-on-surface uppercase tracking-wider">{t("system_info.title")}</h2>
              </div>
              <div className="flex-1 flex flex-col gap-4">
                <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                  <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.core_version")}</span>
                  <span className="font-data-sm text-data-sm text-on-surface">{status?.build ?? "3.0.42_STABLE"}</span>
                </div>
                <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                  <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.kernel_status")}</span>
                  <span className="font-data-sm text-data-sm text-secondary bg-secondary/10 px-2 py-0.5 border border-secondary/30">
                    {translateKernelStatus(status?.kernel_status ?? "ONLINE")}
                  </span>
                </div>
                <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                  <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.uptime")}</span>
                  <span className="font-data-sm text-data-sm text-on-surface">{status?.uptime ?? "—"}</span>
                </div>
                <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                  <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.memory_usage")}</span>
                  <span className="font-data-sm text-data-sm text-on-surface">{status?.memory_usage ?? "—"}</span>
                </div>
                <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                  <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.redis")}</span>
                  <span className={`font-data-sm text-data-sm ${health?.redis === "connected" ? "text-secondary" : "text-kill"}`}>
                    {health?.redis === "connected" ? `● ${tc("connected")}` : `○ ${tc("not_connected")}`}
                  </span>
                </div>
                {metrics && (
                  <>
                    <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                      <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.http_requests")}</span>
                      <span className="font-data-sm text-data-sm text-on-surface">
                        {Object.entries(metrics.counters).filter(([k]) => k.includes("http_requests")).reduce((s, [, v]) => s + v, 0)}
                      </span>
                    </div>
                    <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                      <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.auth_failures")}</span>
                      <span className="font-data-sm text-data-sm text-kill">
                        {metrics.counters["auth_failures_total"] ?? 0}
                      </span>
                    </div>
                    <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                      <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.rate_limit_rejections")}</span>
                      <span className="font-data-sm text-data-sm text-tertiary">
                        {metrics.counters["rate_limit_rejections_total"] ?? 0}
                      </span>
                    </div>
                    {metrics.histograms["http_request_duration_seconds"] && (
                      <div className="flex justify-between border-b border-dashed border-outline-variant pb-2">
                        <span className="font-label-xs text-label-xs text-on-surface-variant uppercase">{t("system_info.latency_p95")}</span>
                        <span className="font-data-sm text-data-sm text-on-surface">
                          {metrics.histograms["http_request_duration_seconds"].p95.toFixed(3)}s
                        </span>
                      </div>
                    )}
                  </>
                )}
              </div>
            </section>
          </div>
        </div>
      </div>
      <AddExchangeKeyModal open={showAddKey} onClose={() => setShowAddKey(false)} onVerified={handleKeyVerified} />
    </div>
  );
}
