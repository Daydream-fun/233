interface SliderIndicatorProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  color?: string;
  markers?: string[];
  disabled?: boolean;
  onChange?: (v: number) => void;
}

export function SliderIndicator({
  label,
  value,
  min,
  max,
  step = 0.01,
  unit,
  color,
  markers,
  disabled = true,
  onChange,
}: SliderIndicatorProps) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between font-data-sm text-data-sm mb-1">
        <span className="text-on-surface-variant">{label}</span>
        <span style={color ? { color } : { color: "var(--color-primary)" }}>
          {value >= 0 ? "+" : ""}{value.toFixed(2)}{unit ? ` ${unit}` : ""}
        </span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange?.(parseFloat(e.target.value))}
        className="w-full accent-primary-container"
      />
      {markers && (
        <div className="flex justify-between font-label-xs text-label-xs text-outline mt-1">
          {markers.map((m, i) => <span key={i}>{m}</span>)}
        </div>
      )}
    </div>
  );
}