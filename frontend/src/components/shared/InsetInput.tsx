interface InsetInputProps {
  label: string;
  value: string | number;
  type?: "number" | "text" | "password";
  step?: number;
  min?: number;
  max?: number;
  hint?: string;
  hintColor?: string;
  suffix?: string;
  onChange?: (v: string) => void;
}

export function InsetInput({ label, value, type = "number", step, min, max, hint, hintColor, suffix, onChange }: InsetInputProps) {
  return (
    <div className="flex flex-col gap-1">
      <label className="font-label-xs text-label-xs text-outline uppercase tracking-wider flex justify-between">
        <span>{label}</span>
        {hint && <span style={hintColor ? { color: hintColor } : { color: "var(--color-outline)" }}>{hint}</span>}
      </label>
      <div className="relative">
        <input
          type={type}
          value={value}
          step={step}
          min={min}
          max={max}
          onChange={(e) => onChange?.(e.target.value)}
          className="bg-surface-container-lowest border border-outline-variant w-full px-2 py-1.5 font-data-sm text-data-sm text-on-surface focus:ring-1 focus:ring-primary-container focus:border-primary-container outline-none transition-all caret-primary-container"
        />
        {suffix && (
          <span className="absolute right-2 top-1.5 font-data-sm text-data-sm text-outline">{suffix}</span>
        )}
      </div>
    </div>
  );
}