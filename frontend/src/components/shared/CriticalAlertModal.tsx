import { useTranslation } from "react-i18next";
import { useAlertStore } from "../../stores/alertStore";

export function CriticalAlertModal() {
  const { t } = useTranslation("alerts");
  const criticalModalOpen = useAlertStore((s) => s.criticalModalOpen);
  const currentCriticalAlert = useAlertStore((s) => s.currentCriticalAlert);
  const acknowledgeCritical = useAlertStore((s) => s.acknowledgeCritical);

  if (!criticalModalOpen || !currentCriticalAlert) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80">
      <div className="w-full max-w-md border border-kill bg-surface-container flex flex-col">
        <div className="flex items-center gap-3 px-4 py-3 border-b border-kill bg-kill/10">
          <span className="material-symbols-outlined text-kill text-[20px]">warning</span>
          <span className="font-data-md text-data-md font-bold text-kill">{t("critical_modal.title")}</span>
        </div>
        <div className="px-4 py-4 flex flex-col gap-3">
          <div className="font-data-sm text-data-sm text-on-surface-variant">
            {currentCriticalAlert.source}
          </div>
          <div className="font-body-md text-body-md text-on-surface">
            {currentCriticalAlert.message}
          </div>
          <div className="font-data-sm text-data-sm text-on-surface-variant">
            {new Date(currentCriticalAlert.timestamp * 1000).toLocaleString()}
          </div>
        </div>
        <div className="px-4 py-3 border-t border-outline-variant flex justify-end">
          <button
            onClick={acknowledgeCritical}
            className="px-4 py-2 bg-kill text-on-error font-data-sm text-data-sm hover:bg-kill/80"
          >
            {t("critical_modal.acknowledge")}
          </button>
        </div>
      </div>
    </div>
  );
}
