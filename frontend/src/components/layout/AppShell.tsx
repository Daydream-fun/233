import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import { KillSwitch } from "../shared/KillSwitch";
import { StatusIndicator } from "../shared/StatusIndicator";
import { LanguageSwitcher } from "../shared/LanguageSwitcher";
import { useConfigStore, useStrategyStore, initWsSubscriptions } from "../../stores";
import type { SystemStatus } from "../../types";
import { api } from "../../api/client";
import { wsManager } from "../../api/websocket";

export function AppShell() {
  const { t } = useTranslation("nav");
  const status = useConfigStore((s: { status: SystemStatus | null }) => s.status);
  const setStatus = useConfigStore((s: { setStatus: (st: SystemStatus) => void }) => s.setStatus);
  const navigate = useNavigate();

  const NAV_ITEMS = [
    { to: "/", icon: "dashboard", label: t("dashboard") },
    { to: "/command", icon: "terminal", label: t("command_center") },
    { to: "/pricing", icon: "candlestick_chart", label: t("pricing") },
    { to: "/alerts", icon: "notification_important", label: t("alert_center") },
    { to: "/audit", icon: "fact_check", label: t("audit_log") },
    { to: "/logs", icon: "list_alt", label: t("activity_log") },
    { to: "/settings", icon: "settings", label: t("system_settings") },
  ];

  useEffect(() => {
    api.getStatus().then(setStatus).catch(() => {});
    api.getKeysStatus().then((ks) => {
      if (!ks.configured) {
        navigate("/onboarding", { replace: true });
      }
    }).catch(() => {});
    api.getStrategyAgents().then((agents) => {
      useStrategyStore.getState().setAgents(agents);
    }).catch(() => {});
    initWsSubscriptions();
    wsManager.connect();
    return () => wsManager.disconnect();
  }, []);

  const services = status?.services;

  return (
    <div className="h-screen w-screen flex overflow-hidden bg-background text-on-surface">
      <nav className="hidden md:flex flex-col z-40 bg-surface-container-low border-r border-outline-variant w-16 hover:w-64 transition-all duration-75 group overflow-hidden flex-shrink-0">
        <div className="p-4 border-b border-outline-variant opacity-0 group-hover:opacity-100 transition-opacity duration-150 whitespace-nowrap">
          <div className="font-data-md text-data-md font-bold text-on-surface">{t("brand_name")}</div>
          <div className="font-data-sm text-data-sm text-secondary">{t("brand_version")}</div>
        </div>
        <div className="flex-1 py-2 flex flex-col gap-1">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `flex items-center px-4 py-3 gap-4 transition-all duration-150 whitespace-nowrap ${
                  isActive
                    ? "text-secondary border-l-2 border-secondary bg-surface-container-high"
                    : "text-on-surface-variant hover:text-on-surface hover:bg-surface-variant"
                }`
              }
            >
              <span className="material-symbols-outlined text-[20px] min-w-[20px]">{item.icon}</span>
              <span className="font-data-sm text-data-sm opacity-0 group-hover:opacity-100 transition-opacity duration-150">
                {item.label}
              </span>
            </NavLink>
          ))}
        </div>
      </nav>

      <div className="flex-1 flex flex-col overflow-hidden">
        <header className="flex justify-between items-center w-full px-panel-padding h-12 border-b border-outline-variant bg-background flex-shrink-0">
          <div className="flex items-center gap-6">
            <span className="font-data-lg text-data-lg font-bold text-primary tracking-tighter">{t("brand_name")}</span>
            <div className="hidden md:flex gap-4">
              <StatusIndicator label={t("service.data_ingestion")} active={services?.data_ingestion ?? false} />
              <StatusIndicator label={t("service.hmm_engine")} active={services?.hmm_engine ?? false} />
              <StatusIndicator label={t("service.rl_optimizer")} active={services?.rl_optimizer ?? false} />
              <StatusIndicator label={t("service.redis_bus")} active={services?.redis_bus ?? false} />
            </div>
          </div>
          <div className="flex items-center gap-3">
            <LanguageSwitcher />
            <KillSwitch />
          </div>
        </header>

        <main className="flex-1 overflow-y-auto overflow-x-hidden">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
