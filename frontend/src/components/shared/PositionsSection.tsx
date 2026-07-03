import { useState, useEffect } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import type { PositionData } from "../../types";

export function PositionsSection() {
  const { t } = useTranslation("hud");
  const [positions, setPositions] = useState<PositionData[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.getPositions().then((data) => {
      setPositions(Array.isArray(data) ? data : []);
      setLoading(false);
    }).catch(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2">
        <div className="font-label-xs text-label-xs text-outline uppercase">{t("positions.title")}</div>
        <div className="text-on-surface-variant font-data-sm text-data-sm">{t("positions.loading")}</div>
      </div>
    );
  }

  if (positions.length === 0) {
    return (
      <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2">
        <div className="font-label-xs text-label-xs text-outline uppercase">{t("positions.title")}</div>
        <div className="text-on-surface-variant font-data-sm text-data-sm text-center py-4">{t("positions.no_positions")}</div>
      </div>
    );
  }

  return (
    <div className="bg-surface-container border border-outline-variant p-panel-padding flex flex-col gap-2">
      <div className="font-label-xs text-label-xs text-outline uppercase">{t("positions.title")}</div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse">
          <thead>
            <tr className="border-b border-outline-variant">
              <th className="text-left font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("positions.column.symbol")}</th>
              <th className="text-left font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("positions.column.side")}</th>
              <th className="text-right font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("positions.column.qty")}</th>
              <th className="text-right font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("positions.column.entry")}</th>
              <th className="text-right font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("positions.column.pnl")}</th>
              <th className="text-right font-label-xs text-label-xs text-on-surface-variant px-2 py-1">{t("positions.column.delta")}</th>
            </tr>
          </thead>
          <tbody>
            {positions.map((pos, i) => (
              <tr key={i} className="border-b border-outline-variant/50 hover:bg-surface-container-high">
                <td className="font-data-sm text-data-sm text-on-surface px-2 py-1">{pos.symbol}</td>
                <td className={`font-data-sm text-data-sm px-2 py-1 ${pos.side === "buy" ? "text-secondary" : "text-kill"}`}>
                  {pos.side?.toUpperCase()}
                </td>
                <td className="font-data-sm text-data-sm text-on-surface px-2 py-1 text-right">{pos.quantity}</td>
                <td className="font-data-sm text-data-sm text-on-surface px-2 py-1 text-right">{pos.entry_price?.toFixed(2)}</td>
                <td className={`font-data-sm text-data-sm px-2 py-1 text-right ${(pos.unrealized_pnl ?? 0) >= 0 ? "text-secondary" : "text-kill"}`}>
                  {(pos.unrealized_pnl ?? 0).toFixed(2)}
                </td>
                <td className="font-data-sm text-data-sm text-on-surface-variant px-2 py-1 text-right">{pos.delta?.toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
