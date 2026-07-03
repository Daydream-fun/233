import { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { AuditLogEntry } from "../../types";

export function AuditLogPage() {
  const { t } = useTranslation("audit");
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const fetchLogs = async () => {
      try {
        const data = await api.getAuditLogs();
        setLogs(Array.isArray(data) ? data : []);
      } catch (err: any) {
        setError(err.message || t("load_failed"));
      } finally {
        setLoading(false);
      }
    };
    fetchLogs();
  }, []);

  const handleExport = async () => {
    try {
      const data = await api.exportAuditLogs();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `audit_logs_${Date.now()}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {}
  };

  return (
    <div className="h-full flex flex-col p-panel-padding gap-4">
      <div className="flex items-center justify-between">
        <h1 className="font-data-lg text-data-lg font-bold text-primary">{t("title")}</h1>
        <button
          onClick={handleExport}
          className="px-3 py-1 border border-outline-variant text-on-surface-variant font-data-sm text-data-sm hover:bg-surface-container-high"
        >
          {t("export")}
        </button>
      </div>

      {error && (
        <span className="font-data-sm text-data-sm text-kill">{error}</span>
      )}

      <div className="flex-1 overflow-y-auto">
        {loading ? (
          <div className="flex items-center justify-center h-full text-on-surface-variant font-data-sm text-data-sm">
            {t("loading")}
          </div>
        ) : logs.length === 0 ? (
          <div className="flex items-center justify-center h-full text-on-surface-variant font-data-sm text-data-sm">
            {t("no_logs")}
          </div>
        ) : (
          <table className="w-full border-collapse">
            <thead>
              <tr className="border-b border-outline-variant">
                <th className="text-left font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("column.timestamp")}</th>
                <th className="text-left font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("column.module")}</th>
                <th className="text-left font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("column.level")}</th>
                <th className="text-left font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("column.message")}</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((log, i) => (
                <tr key={i} className="border-b border-outline-variant/50 hover:bg-surface-container-high">
                  <td className="font-data-sm text-data-sm text-on-surface-variant px-2 py-1 whitespace-nowrap">
                    {typeof log.timestamp === "number"
                      ? new Date(log.timestamp * 1000).toLocaleString()
                      : String(log.timestamp)}
                  </td>
                  <td className="font-data-sm text-data-sm text-on-surface-variant px-2 py-1">
                    {log.module || log.source || "-"}
                  </td>
                  <td className="font-data-sm text-data-sm px-2 py-1">
                    <span className={
                      log.level === "CRITICAL"
                        ? "text-kill"
                        : log.level === "WARNING"
                        ? "text-tertiary"
                        : "text-primary"
                    }>
                      {log.level || "-"}
                    </span>
                  </td>
                  <td className="font-data-sm text-data-sm text-on-surface px-2 py-1">
                    {log.message || JSON.stringify(log.details || "").slice(0, 80)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
