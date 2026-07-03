import { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { DataGrid } from "../../components/shared/DataGrid";
import { api } from "../../api/client";
import type { OptionQuote, GreeksVectorized } from "../../types";

export function PricingPage() {
  const { t } = useTranslation("pricing");
  const [options, setOptions] = useState<OptionQuote[]>([]);
  const [greeks, setGreeks] = useState<GreeksVectorized | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const OPTION_COLUMNS = [
    { key: "symbol" as const, label: t("column.symbol"), width: "140px" },
    { key: "strike" as const, label: t("column.strike"), width: "80px", align: "right" as const },
    { key: "option_type" as const, label: t("column.type"), width: "50px" },
    { key: "bid" as const, label: t("column.bid"), width: "70px", align: "right" as const },
    { key: "ask" as const, label: t("column.ask"), width: "70px", align: "right" as const },
    { key: "implied_vol" as const, label: t("column.iv"), width: "70px", align: "right" as const },
    { key: "delta" as const, label: t("column.delta"), width: "60px", align: "right" as const },
    { key: "gamma" as const, label: t("column.gamma"), width: "60px", align: "right" as const },
    { key: "theta" as const, label: t("column.theta"), width: "60px", align: "right" as const },
    { key: "vega" as const, label: t("column.vega"), width: "60px", align: "right" as const },
    { key: "vanna" as const, label: t("column.vanna"), width: "60px", align: "right" as const },
    { key: "charm" as const, label: t("column.charm"), width: "60px", align: "right" as const },
    { key: "vomma" as const, label: t("column.vomma"), width: "60px", align: "right" as const },
  ];

  useEffect(() => {
    const fetchData = async () => {
      try {
        const [opts, g] = await Promise.all([
          api.getOptionChain(),
          api.getGreeks(),
        ]);
        setOptions(Array.isArray(opts) ? opts : []);
        setGreeks(g && typeof g === "object" && "delta" in g ? g : null);
      } catch (err: any) {
        setError(err.message || t("load_failed"));
      } finally {
        setLoading(false);
      }
    };
    fetchData();
  }, []);

  const greekSummary = greeks
    ? [
        { name: t("greeks.delta"), value: greeks.delta?.[0]?.toFixed(4) ?? "—" },
        { name: t("greeks.gamma"), value: greeks.gamma?.[0]?.toFixed(4) ?? "—" },
        { name: t("greeks.theta"), value: greeks.theta?.[0]?.toFixed(4) ?? "—" },
        { name: t("greeks.vega"), value: greeks.vega?.[0]?.toFixed(4) ?? "—" },
        { name: t("greeks.vanna"), value: greeks.vanna?.[0]?.toFixed(4) ?? "—" },
        { name: t("greeks.charm"), value: greeks.charm?.[0]?.toFixed(4) ?? "—" },
        { name: t("greeks.vomma"), value: greeks.vomma?.[0]?.toFixed(4) ?? "—" },
        { name: t("greeks.rho"), value: greeks.rho?.[0]?.toFixed(4) ?? "—" },
      ]
    : null;

  return (
    <div className="flex flex-col h-full">
      <div className="px-6 py-4 border-b border-outline-variant bg-background/80 sticky top-0 z-10 flex justify-between items-end">
        <div>
          <h1 className="font-headline-sm text-headline-sm text-on-surface mb-1 flex items-center gap-2">
            <span className="material-symbols-outlined text-primary-container">candlestick_chart</span>
            {t("title")}
          </h1>
          <p className="font-data-sm text-data-sm text-outline">{t("subtitle")}</p>
        </div>
      </div>

      {error && (
        <div className="px-6 py-2 font-data-sm text-data-sm text-kill">{error}</div>
      )}

      <div className="flex-1 p-4 grid grid-cols-12 gap-gutter overflow-hidden">
        <div className="col-span-12 xl:col-span-8 bg-surface-container border border-outline-variant flex flex-col overflow-hidden">
          <div className="border-b border-outline-variant px-panel-padding py-2 bg-surface-container-lowest">
            <div className="font-data-md text-data-md font-bold text-on-surface">{t("option_chain")}</div>
          </div>
          <div className="flex-1 overflow-auto">
            {loading ? (
              <div className="flex items-center justify-center h-full text-on-surface-variant font-data-sm text-data-sm">
                {t("loading")}
              </div>
            ) : (
              <DataGrid columns={OPTION_COLUMNS} data={options} />
            )}
          </div>
        </div>

        <div className="col-span-12 xl:col-span-4 flex flex-col gap-gutter">
          <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-3">
            <div className="font-label-xs text-label-xs text-outline uppercase">{t("greeks_summary")}</div>
            <div className="grid grid-cols-2 gap-3">
              {(greekSummary ?? ["delta", "gamma", "theta", "vega", "vanna", "charm", "vomma", "rho"].map((g) => ({
                name: t(`greeks.${g}`),
                value: "—",
              }))).map((g) => (
                <div key={g.name} className="flex flex-col items-center bg-surface-container-lowest border border-outline-variant p-2">
                  <span className="font-label-xs text-label-xs text-outline">{g.name}</span>
                  <span className="font-data-md text-data-md font-bold text-on-surface-variant">{g.value}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2 flex-1">
            <div className="font-label-xs text-label-xs text-outline uppercase">{t("iv_surface")}</div>
            <div className="flex-1 bg-surface-container-lowest border border-outline-variant flex items-center justify-center text-outline font-data-sm text-data-sm">
              {t("iv_surface_placeholder")}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
