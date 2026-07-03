interface BigNumberProps {
  value: string | number;
  label?: string;
  color?: string;
  size?: "md" | "lg" | "xl";
}

export function BigNumber({ value, label, color, size = "lg" }: BigNumberProps) {
  const sizeClass = size === "xl" ? "text-[32px] leading-none" : size === "lg" ? "font-data-lg text-data-lg" : "font-data-md text-data-md";
  return (
    <div className="flex flex-col items-center gap-1">
      {label && <div className="font-label-xs text-label-xs text-outline uppercase">{label}</div>}
      <div className={`font-data-lg font-bold ${sizeClass}`} style={color ? { color } : { color: "var(--color-primary)" }}>
        {value}
      </div>
    </div>
  );
}