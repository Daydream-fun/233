
interface DataGridProps<T> {
  columns: { key: keyof T; label: string; width?: string; align?: "left" | "right" }[];
  data: T[];
  rowHeight?: number;
  onRowClick?: (row: T) => void;
}

export function DataGrid<T extends Record<string, any>>({
  columns,
  data,
  rowHeight = 26,
  onRowClick,
}: DataGridProps<T>) {
  return (
    <div className="flex flex-col overflow-hidden h-full">
      <div
        className="grid gap-2 px-panel-padding py-1 border-b border-outline-variant bg-surface-container-low font-label-xs text-label-xs text-outline"
        style={{ gridTemplateColumns: columns.map((c) => c.width || "1fr").join(" ") }}
      >
        {columns.map((c) => (
          <div key={String(c.key)} className={c.align === "right" ? "text-right" : ""}>
            {c.label}
          </div>
        ))}
      </div>
      <div className="flex-1 overflow-y-auto font-data-sm text-data-sm">
        {data.map((row, i) => (
          <div
            key={i}
            className="grid gap-2 px-panel-padding items-center border-b border-outline-variant/30 hover:bg-surface-variant/50 cursor-pointer"
            style={{
              gridTemplateColumns: columns.map((c) => c.width || "1fr").join(" "),
              height: `${rowHeight}px`,
              backgroundColor: i % 2 === 1 ? "rgba(255,255,255,0.02)" : undefined,
            }}
            onClick={() => onRowClick?.(row)}
          >
            {columns.map((c) => (
              <div key={String(c.key)} className={`truncate ${c.align === "right" ? "text-right" : "text-on-surface-variant"}`}>
                {row[c.key]}
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}