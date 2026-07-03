interface StatusIndicatorProps {
  label: string;
  active: boolean;
}

export function StatusIndicator({ label, active }: StatusIndicatorProps) {
  return (
    <span className="font-label-xs text-label-xs font-bold flex items-center gap-1">
      <span
        className={`w-1.5 h-1.5 rounded-full ${active ? "bg-secondary-fixed animate-pulse shadow-[0_0_8px_rgba(107,255,143,0.6)]" : "bg-outline"}`}
      />
      <span className={active ? "text-secondary" : "text-outline"}>{label}</span>
    </span>
  );
}