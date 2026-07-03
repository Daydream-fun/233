import { useTranslation } from "react-i18next";
import { useLogStore } from "../../stores";
import { DataGrid } from "../../components/shared/DataGrid";

export function ActivityLog() {
  const { t } = useTranslation("activity");
  const logs = useLogStore((s) => s.logs);
  const executions = useLogStore((s) => s.executions);
  const clearLogs = useLogStore((s) => s.clearLogs);

  const LOG_COLUMNS = [
    { key: "timestamp" as const, label: t("column.timestamp"), width: "120px" },
    { key: "source" as const, label: t("column.source"), width: "100px" },
    { key: "level" as const, label: t("column.level"), width: "80px" },
    { key: "payload" as const, label: t("column.payload") },
  ];

  const EXEC_COLUMNS = [
    { key: "symbol" as const, label: t("column.sym"), width: "60px" },
    { key: "side" as const, label: t("column.side"), width: "40px" },
    { key: "size" as const, label: t("column.size"), width: "1fr", align: "right" as const },
    { key: "price" as const, label: t("column.price"), width: "1fr", align: "right" as const },
    { key: "obi" as const, label: t("column.obi"), width: "40px", align: "right" as const },
  ];

  const logRows = logs.map((l) => ({
    ...l,
    level: l.level as string,
  }));

  const execRows = executions.map((e) => ({
    ...e,
    side: e.side as string,
    size: e.size.toFixed(2),
    price: e.price.toFixed(1),
    obi: e.obi.toFixed(1),
  }));

  return (
    <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-gutter h-full overflow-hidden">
      <section className="lg:col-span-8 xl:col-span-9 bg-background flex flex-col overflow-hidden">
        <div className="border-b border-outline-variant px-panel-padding py-2 flex justify-between items-center bg-surface-container-lowest">
          <div className="font-data-md text-data-md font-bold text-on-surface flex items-center gap-2">
            <span className="w-2 h-2 bg-secondary animate-pulse" />
            {t("system_log")}
          </div>
          <div className="flex gap-2">
            <button className="text-label-xs font-label-xs text-outline hover:text-on-surface border border-outline-variant px-2 py-1 bg-surface-container hover:bg-surface-variant transition-colors">
              {t("export")}
            </button>
            <button
              onClick={clearLogs}
              className="text-label-xs font-label-xs text-outline hover:text-on-surface border border-outline-variant px-2 py-1 bg-surface-container hover:bg-surface-variant transition-colors"
            >
              {t("clear")}
            </button>
          </div>
        </div>
        <DataGrid columns={LOG_COLUMNS} data={logRows} />
      </section>

      <section className="lg:col-span-4 xl:col-span-3 bg-surface-container-low flex flex-col overflow-hidden border-l border-outline-variant">
        <div className="border-b border-outline-variant px-panel-padding py-2 bg-surface-container-lowest">
          <div className="font-data-md text-data-md font-bold text-on-surface">{t("execution_feed")}</div>
        </div>
        <DataGrid columns={EXEC_COLUMNS} data={execRows} />
      </section>
    </div>
  );
}
