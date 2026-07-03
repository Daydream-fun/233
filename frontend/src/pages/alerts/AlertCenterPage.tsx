import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAlertStore, type AlertEntry, type AlertLevel } from "../../stores/alertStore";
import { translateAlertLevel } from "../../utils/wsEnumTranslator";

const LEVEL_ORDER: Record<AlertLevel, number> = {
  CRITICAL: 0,
  WARNING: 1,
  INFO: 2,
};

const LEVEL_COLORS: Record<AlertLevel, string> = {
  CRITICAL: "text-kill border-kill",
  WARNING: "text-tertiary border-tertiary",
  INFO: "text-primary border-primary",
};

const LEVEL_BG: Record<AlertLevel, string> = {
  CRITICAL: "bg-kill/10",
  WARNING: "bg-tertiary/10",
  INFO: "bg-primary/10",
};

export function AlertCenterPage() {
  const { t } = useTranslation("alerts");
  const alerts = useAlertStore((s) => s.alerts);
  const dismissAlert = useAlertStore((s) => s.dismissAlert);
  const clearAll = useAlertStore((s) => s.clearAll);
  const [levelFilter, setLevelFilter] = useState<AlertLevel | "ALL">("ALL");
  const [moduleFilter, setModuleFilter] = useState<string>("ALL");

  const modules = ["ALL", ...Array.from(new Set(alerts.map((a) => a.source)))];

  const filtered = alerts
    .filter((a) => levelFilter === "ALL" || a.level === levelFilter)
    .filter((a) => moduleFilter === "ALL" || a.source === moduleFilter)
    .sort((a, b) => {
      const ld = LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level];
      if (ld !== 0) return ld;
      return b.timestamp - a.timestamp;
    });

  const cutoff = Date.now() - 30 * 86400000;
  const recentAlerts = filtered.filter((a) => a.timestamp * 1000 > cutoff);

  return (
    <div className="h-full flex flex-col p-panel-padding gap-4">
      <div className="flex items-center justify-between">
        <h1 className="font-data-lg text-data-lg font-bold text-primary">{t("title")}</h1>
        <button
          onClick={clearAll}
          className="px-3 py-1 border border-outline-variant text-on-surface-variant font-data-sm text-data-sm hover:bg-surface-container-high"
        >
          {t("clear_all")}
        </button>
      </div>

      <div className="flex gap-2 items-center">
        <select
          value={levelFilter}
          onChange={(e) => setLevelFilter(e.target.value as AlertLevel | "ALL")}
          className="bg-surface-container border border-outline-variant text-on-surface font-data-sm text-data-sm px-2 py-1"
        >
          <option value="ALL">{t("level.ALL")}</option>
          <option value="CRITICAL">{t("level.CRITICAL")}</option>
          <option value="WARNING">{t("level.WARNING")}</option>
          <option value="INFO">{t("level.INFO")}</option>
        </select>
        <select
          value={moduleFilter}
          onChange={(e) => setModuleFilter(e.target.value)}
          className="bg-surface-container border border-outline-variant text-on-surface font-data-sm text-data-sm px-2 py-1"
        >
          {modules.map((m) => (
            <option key={m} value={m}>{m === "ALL" ? t("module.ALL") : m.toUpperCase()}</option>
          ))}
        </select>
        <span className="font-data-sm text-data-sm text-on-surface-variant ml-auto">
          {t("alert_count", { count: recentAlerts.length })}
        </span>
      </div>

      <div className="flex-1 overflow-y-auto flex flex-col gap-1">
        {recentAlerts.length === 0 && (
          <div className="flex items-center justify-center h-full text-on-surface-variant font-data-sm text-data-sm">
            {t("no_alerts")}
          </div>
        )}
        {recentAlerts.map((alert) => (
          <AlertRow key={alert.id} alert={alert} onDismiss={() => dismissAlert(alert.id)} />
        ))}
      </div>
    </div>
  );
}

function AlertRow({ alert, onDismiss }: { alert: AlertEntry; onDismiss: () => void }) {
  const { t } = useTranslation("alerts");
  const ts = new Date(alert.timestamp * 1000);
  const timeStr = ts.toLocaleTimeString("en-US", { hour12: false });

  return (
    <div
      className={`flex items-center gap-3 px-3 py-2 border-l-2 ${LEVEL_COLORS[alert.level]} ${LEVEL_BG[alert.level]}`}
    >
      <span className="font-label-xs text-label-xs min-w-[60px]">{translateAlertLevel(alert.level)}</span>
      <span className="font-data-sm text-data-sm text-on-surface-variant min-w-[120px]">
        {alert.source}
      </span>
      <span className="font-data-sm text-data-sm text-on-surface flex-1">{alert.message}</span>
      <span className="font-data-sm text-data-sm text-on-surface-variant min-w-[70px] text-right">
        {timeStr}
      </span>
      <button
        onClick={onDismiss}
        className="text-on-surface-variant hover:text-on-surface font-data-sm text-data-sm px-1"
      >
        {t("dismiss")}
      </button>
    </div>
  );
}
