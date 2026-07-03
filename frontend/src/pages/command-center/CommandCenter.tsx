import { useTranslation } from "react-i18next";
import { useRlStore, useStrategyStore } from "../../stores";
import { InsetInput } from "../../components/shared/InsetInput";
import { api } from "../../api/client";
import { useState } from "react";

export function CommandCenter() {
  const { t } = useTranslation("command");
  const rlParams = useRlStore((s) => s.params);
  const ppoStatus = useRlStore((s) => s.ppoStatus);
  const agents = useStrategyStore((s) => s.agents);
  const toggleAgent = useStrategyStore((s) => s.toggleAgent);

  const [localParams, setLocalParams] = useState(rlParams);

  const handleParamChange = (key: string, value: string) => {
    const num = parseFloat(value);
    if (isNaN(num)) return;
    const updated = { ...localParams, [key]: num } as any;
    setLocalParams(updated);
    api.updateRlParams({ [key]: num }).catch(() => {});
  };

  return (
    <div className="flex flex-col h-full">
      <div className="px-6 py-4 border-b border-outline-variant bg-background/80 sticky top-0 z-10 flex justify-between items-end">
        <div>
          <h1 className="font-headline-sm text-headline-sm text-on-surface mb-1 flex items-center gap-2">
            <span className="material-symbols-outlined text-primary-container">terminal</span>
            {t("title")}
          </h1>
          <p className="font-data-sm text-data-sm text-outline">{t("subtitle")}</p>
        </div>
        {ppoStatus && (
          <span className="px-2 py-1 bg-surface-container border border-outline-variant font-label-xs text-label-xs text-on-surface-variant">
            {t("window_info", { current: ppoStatus.current_window, total: ppoStatus.total_windows, sortino: ppoStatus.best_sortino.toFixed(1) })}
          </span>
        )}
      </div>

      <div className="p-4 grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-gutter auto-rows-min">
        <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-4 focus-within:border-primary-container transition-colors">
          <div className="flex justify-between items-center border-b border-outline-variant pb-2">
            <h2 className="font-data-md text-data-md text-on-surface font-semibold flex items-center gap-2">
              <span className="material-symbols-outlined text-[16px] text-tertiary-container">psychology</span>
              {t("rl.title")}
            </h2>
          </div>
          <div className="space-y-4">
            <InsetInput
              label={t("rl.hmm_smoothing_coefficient")}
              value={localParams?.hmm_smoothing_coefficient ?? 1.0}
              step={0.1}
              hint={t("rl.hmm_smoothing_coefficient_hint")}
              hintColor="var(--color-tertiary-container)"
              onChange={(v) => handleParamChange("hmm_smoothing_coefficient", v)}
            />
            <div className="flex flex-col gap-1">
              <label className="font-label-xs text-label-xs text-outline uppercase tracking-wider flex justify-between">
                <span>{t("rl.kama_efficiency_sensitivity")}</span>
                <span className="text-primary-container">{localParams?.kama_efficiency_sensitivity?.toFixed(2) ?? "0.75"}</span>
              </label>
              <input
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={localParams?.kama_efficiency_sensitivity ?? 0.75}
                className="w-full accent-primary-container"
                onChange={(e) => handleParamChange("kama_efficiency_sensitivity", e.target.value)}
              />
            </div>
            <InsetInput
              label={t("rl.iv_delta_slope")}
              value={localParams?.iv_delta_slope ?? -0.25}
              step={0.01}
              max={-0.01}
              hint={t("rl.iv_delta_slope_hint")}
              hintColor="var(--color-error)"
              onChange={(v) => handleParamChange("iv_delta_slope", v)}
            />
            <InsetInput
              label={t("rl.soft_update_tau")}
              value={localParams?.soft_update_tau ?? 0.005}
              step={0.001}
              hint={t("rl.soft_update_tau_hint")}
              hintColor="var(--color-tertiary-container)"
              onChange={(v) => handleParamChange("soft_update_tau", v)}
            />
            <InsetInput
              label={t("rl.prior_strength_alpha")}
              value={localParams?.prior_strength_alpha ?? 1.0}
              step={0.1}
              hint={t("rl.prior_strength_alpha_hint")}
              hintColor="var(--color-tertiary-container)"
              onChange={(v) => handleParamChange("prior_strength_alpha", v)}
            />
          </div>
        </div>

        <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-4 focus-within:border-primary-container transition-colors">
          <div className="flex justify-between items-center border-b border-outline-variant pb-2">
            <h2 className="font-data-md text-data-md text-on-surface font-semibold flex items-center gap-2">
              <span className="material-symbols-outlined text-[16px] text-error">gavel</span>
              {t("risk.title")}
            </h2>
          </div>
          <div className="grid grid-cols-2 gap-unit">
            <InsetInput
              label={t("risk.max_margin_ratio")}
              value={localParams?.max_margin_ratio ?? 0.1}
              step={0.01}
              max={0.15}
              hint={t("risk.max_margin_ratio_hint")}
              hintColor="var(--color-error)"
              onChange={(v) => handleParamChange("max_margin_ratio", v)}
            />
            <InsetInput
              label={t("risk.max_delta_abs")}
              value={localParams?.max_delta_abs ?? 0.25}
              step={0.01}
              max={0.3}
              hint={t("risk.max_delta_abs_hint")}
              hintColor="var(--color-error)"
              onChange={(v) => handleParamChange("max_delta_abs", v)}
            />
          </div>
        </div>

        <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-4 focus-within:border-primary-container transition-colors lg:col-span-2 xl:col-span-1">
          <div className="flex justify-between items-center border-b border-outline-variant pb-2">
            <h2 className="font-data-md text-data-md text-on-surface font-semibold flex items-center gap-2">
              <span className="material-symbols-outlined text-[16px] text-secondary">memory</span>
              {t("agents.title")}
            </h2>
          </div>
          <div className="flex flex-col gap-unit">
            {agents.length > 0 ? (
              agents.map((agent) => (
                <label
                  key={agent.id}
                  className="flex items-center justify-between p-2 hover:bg-surface-container-lowest/50 cursor-pointer border border-transparent hover:border-outline-variant transition-colors"
                >
                  <div className="flex flex-col">
                    <span className="font-data-sm text-data-sm text-on-surface">{agent.name}</span>
                    <span className="font-label-xs text-label-xs text-outline">{agent.condition}</span>
                  </div>
                  <input
                    type="checkbox"
                    checked={agent.enabled}
                    onChange={() => {
                      toggleAgent(agent.id);
                      api.toggleStrategy(agent.id, !agent.enabled).catch(() => {});
                    }}
                    className="w-4 h-4 accent-primary-container"
                  />
                </label>
              ))
            ) : (
              <div className="text-outline font-data-sm text-data-sm p-4 text-center">{t("agents.no_agents")}</div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
