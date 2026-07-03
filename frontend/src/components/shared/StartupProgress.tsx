import { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";

interface StartupStep {
  step_name: string;
  passed: boolean;
  error_message: string;
  duration_ms: number;
}

interface StartupStatus {
  all_passed: boolean;
  degraded_mode: boolean;
  steps: StartupStep[];
  timestamp: number;
}

export function StartupProgress() {
  const { t } = useTranslation("common");
  const [status, setStatus] = useState<StartupStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const data = await api.getStartupStatus();
        setStatus(data);
      } catch {} finally {
        setLoading(false);
      }
    };
    fetchStatus();
    const interval = setInterval(fetchStatus, 10000);
    return () => clearInterval(interval);
  }, []);

  if (loading) {
    return (
      <div className="flex flex-col gap-2 p-3 border border-outline-variant bg-surface-container">
        <span className="font-data-sm text-data-sm text-on-surface-variant">{t("checking_status")}</span>
      </div>
    );
  }

  if (!status) {
    return (
      <div className="flex flex-col gap-2 p-3 border border-outline-variant bg-surface-container">
        <span className="font-data-sm text-data-sm text-kill">{t("status_unavailable")}</span>
      </div>
    );
  }

  const passedCount = status.steps.filter((s) => s.passed).length;
  const totalCount = status.steps.length;
  const progressPct = totalCount > 0 ? (passedCount / totalCount) * 100 : 0;

  return (
    <div className="flex flex-col gap-2 p-3 border border-outline-variant bg-surface-container">
      <div className="flex items-center justify-between">
        <span className="font-data-sm text-data-sm text-primary font-bold">{t("startup_status")}</span>
        <span className={`font-label-xs text-label-xs ${status.all_passed ? "text-secondary" : status.degraded_mode ? "text-tertiary" : "text-kill"}`}>
          {status.all_passed ? t("startup.all_passed") : status.degraded_mode ? t("startup.degraded") : t("startup.failed")}
        </span>
      </div>
      <div className="h-1 bg-outline-variant w-full">
        <div
          className={`h-full ${status.all_passed ? "bg-secondary" : status.degraded_mode ? "bg-tertiary" : "bg-kill"}`}
          style={{ width: `${progressPct}%` }}
        />
      </div>
      <div className="flex flex-col gap-1">
        {status.steps.map((step, i) => (
          <div key={i} className="flex items-center gap-2">
            <span className={`material-symbols-outlined text-[14px] ${step.passed ? "text-secondary" : "text-kill"}`}>
              {step.passed ? "check_circle" : "cancel"}
            </span>
            <span className="font-data-sm text-data-sm text-on-surface-variant">{step.step_name}</span>
            {!step.passed && step.error_message && (
              <span className="font-data-sm text-data-sm text-kill">{step.error_message}</span>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
