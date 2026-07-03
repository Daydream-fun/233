interface ChipProps {
  label: string;
  color?: "green" | "red" | "blue" | "orange" | "gray";
}

const colorMap = {
  green: "bg-secondary/10 text-secondary border-secondary/30",
  red: "bg-error/10 text-error border-error/30",
  blue: "bg-primary/10 text-primary border-primary/30",
  orange: "bg-tertiary/10 text-tertiary border-tertiary/30",
  gray: "bg-outline/10 text-outline border-outline/20",
};

export function Chip({ label, color = "gray" }: ChipProps) {
  return (
    <span className={`inline-block px-1 py-[1px] font-label-xs text-label-xs border ${colorMap[color]}`}>
      {label}
    </span>
  );
}