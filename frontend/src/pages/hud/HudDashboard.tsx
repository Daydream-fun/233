import { useTranslation } from "react-i18next";
import { useHmmStore, useObiStore, useRiskStore, useNlpStore, useMacroStore } from "../../stores";
import { BigNumber } from "../../components/shared/BigNumber";
import { ProgressBar } from "../../components/shared/ProgressBar";
import { SliderIndicator } from "../../components/shared/SliderIndicator";
import { PositionsSection } from "../../components/shared/PositionsSection";


const REGIME_COLORS = {
  panic: "#60a5fa",
  bull_trend: "#4ae176",
  chop: "#71717a",
  bubble: "#f97316",
};

export function HudDashboard() {
  const { t } = useTranslation("hud");
  const hmmState = useHmmStore((s) => s.state);
  const obiData = useObiStore((s) => s.data);
  const riskData = useRiskStore((s) => s.data);
  const nlpData = useNlpStore((s) => s.data);
  const macroData = useMacroStore((s) => s.data);

  const prob = hmmState?.probabilities ?? { panic: 0.25, bull_trend: 0.25, chop: 0.25, bubble: 0.25 };

  return (
    <div className="p-panel-padding grid grid-cols-12 gap-gutter h-full content-start">
      <div className="col-span-12 flex gap-1 mb-2 border-b border-outline-variant pb-1">
        <button className="px-3 py-1 font-data-sm text-data-sm text-primary border-b-2 border-primary bg-surface-container-high">
          {t("tab.hud")}
        </button>
      </div>

      <div className="col-span-12 lg:col-span-8 bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2 h-64">
        <div className="font-label-xs text-label-xs text-outline uppercase tracking-widest">{t("regime_matrix")}</div>
        <div className="flex-1 relative w-full bg-surface-container-lowest border border-outline-variant overflow-hidden">
          <div className="w-full flex h-full items-end opacity-80 p-2 gap-1">
            {Object.entries(prob).map(([key, val]) => (
              <div
                key={key}
                className="flex-1 transition-all duration-500 border-t-2"
                style={{
                  height: `${Math.max(val * 100, 2)}%`,
                  backgroundColor: `${REGIME_COLORS[key as keyof typeof REGIME_COLORS]}33`,
                  borderTopColor: REGIME_COLORS[key as keyof typeof REGIME_COLORS],
                }}
              />
            ))}
          </div>
        </div>
        <div className="flex gap-4 font-label-xs text-label-xs text-outline justify-end">
          <span className="text-blue-400">{t("prob_panic")}</span>
          <span className="text-green-400">{t("prob_bull_trend")}</span>
          <span className="text-gray-400">{t("prob_chop")}</span>
          <span className="text-orange-400">{t("prob_bubble")}</span>
        </div>
      </div>

      <div className="col-span-12 lg:col-span-4 flex flex-col gap-gutter">
        <div className="bg-surface-container border border-outline-variant p-panel-padding flex-1 flex flex-col justify-center items-center gap-2 relative">
          <div className="absolute top-2 left-2 font-label-xs text-label-xs text-outline uppercase">{t("obi.title")}</div>
          <BigNumber
            value={obiData?.value?.toFixed(2) ?? "0.00"}
            size="xl"
            color={obiData && obiData.value < -0.5 ? "var(--color-kill)" : "var(--color-primary)"}
          />
          {obiData?.sniper_mode && (
            <div className="flash-red text-white font-data-sm text-data-sm px-2 py-0.5 mt-2">
              {t("obi.sniper_mode_active")}
            </div>
          )}
        </div>

        <div className="bg-surface-container border border-outline-variant p-panel-padding flex-1 flex flex-col gap-3 justify-center">
          <div className="font-label-xs text-label-xs text-outline uppercase">{t("risk.title")}</div>
          <ProgressBar
            label={t("risk.margin_ratio")}
            value={riskData?.margin_ratio ?? 0}
            max={riskData?.margin_ratio_max ?? 0.15}
          />
          <ProgressBar
            label={t("risk.net_delta")}
            value={riskData?.net_delta ?? 0}
            max={riskData?.net_delta_max ?? 0.3}
            colorClass="bg-secondary"
          />
        </div>
      </div>

      <div className="col-span-12 bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-4">
        <div className="font-label-xs text-label-xs text-outline uppercase">{t("nlp.title")}</div>
        <div className="grid grid-cols-2 gap-8">
          <SliderIndicator
            label={t("nlp.sentiment_score")}
            value={nlpData?.sentiment_score ?? 0}
            min={-1}
            max={1}
            markers={["-1.0", "0.0", "1.0"]}
            color="var(--color-primary)"
          />
          <SliderIndicator
            label={t("nlp.hawk_dove_index")}
            value={nlpData?.hawk_dove_index ?? 0}
            min={-1}
            max={1}
            markers={[t("nlp.dove"), t("nlp.neutral"), t("nlp.hawk")]}
            color="var(--color-tertiary)"
          />
        </div>
      </div>

      {macroData && (
        <div className="col-span-12 bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2">
          <div className="font-label-xs text-label-xs text-outline uppercase">{t("macro.title")}</div>
          <div className="grid grid-cols-3 gap-4">
            <div className="flex flex-col items-center">
              <span className="font-label-xs text-label-xs text-outline">VIX</span>
              <span className="font-data-lg text-data-lg font-bold text-tertiary">{macroData.vix.toFixed(2)}</span>
            </div>
            <div className="flex flex-col items-center">
              <span className="font-label-xs text-label-xs text-outline">DGS10</span>
              <span className="font-data-lg text-data-lg font-bold text-primary">{macroData.dgs10.toFixed(2)}%</span>
            </div>
            <div className="flex flex-col items-center">
              <span className="font-label-xs text-label-xs text-outline">SPX</span>
              <span className="font-data-lg text-data-lg font-bold text-secondary">{macroData.spx.toFixed(0)}</span>
            </div>
          </div>
        </div>
      )}

      <div className="col-span-12">
        <PositionsSection />
      </div>
    </div>
  );
}
