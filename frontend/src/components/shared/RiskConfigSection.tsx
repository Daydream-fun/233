import { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { RiskConfig } from "../../types";

export function RiskConfigSection() {
  const { t } = useTranslation("settings");
  const { t: tc } = useTranslation("common");
  const [config, setConfig] = useState<RiskConfig | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.getRiskConfig().then((data) => {
      setConfig(data);
      setLoading(false);
    }).catch(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2">
        <div className="font-label-xs text-label-xs text-outline uppercase">{t("risk_config.title")}</div>
        <div className="text-on-surface-variant font-data-sm text-data-sm">{tc("loading")}</div>
      </div>
    );
  }

  if (!config) {
    return (
      <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2">
        <div className="font-label-xs text-label-xs text-outline uppercase">{t("risk_config.title")}</div>
        <div className="text-on-surface-variant font-data-sm text-data-sm">{t("risk_config.no_data")}</div>
      </div>
    );
  }

  return (
    <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-3">
      <div className="font-label-xs text-label-xs text-outline uppercase">{t("risk_config.title")}</div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {Object.entries(config).map(([section, values]) => (
          <div key={section} className="bg-surface-container-lowest border border-outline-variant p-3 flex flex-col gap-2">
            <div className="font-data-sm text-data-sm font-bold text-primary uppercase">{section}</div>
            <pre className="font-data-xs text-data-xs text-on-surface-variant whitespace-pre-wrap overflow-auto max-h-40">
              {JSON.stringify(values, null, 2)}
            </pre>
          </div>
        ))}
      </div>
    </div>
  );
}
