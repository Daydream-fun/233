interface ProgressBarProps {
  label: string;
  value: number;
  max: number;
  colorClass?: string;
  valueLabel?: string;
}

export function ProgressBar({ label, value, max, colorClass = "bg-error", valueLabel }: ProgressBarProps) {
  const pct = Math.min((value / max) * 100, 100);
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between font-data-sm text-data-sm">
        <span className="text-on-surface-variant">{label}</span>
        <span className={pct > 80 ? "text-error" : "text-secondary"}>
          {valueLabel || `${value.toFixed(2)} / ${max.toFixed(2)}`}
        </span>
      </div>
      <div className="w-full h-1 bg-surface-container-lowest">
        <div className={`h-full ${colorClass} transition-all duration-300`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}