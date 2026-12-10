import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

export function KpiCard({
  label,
  value,
  period,
  className,
  bare = false,
}: {
  label: string;
  value: number | null;
  period?: string;
  className?: string;
  bare?: boolean;
}) {
  return (
    <div
      className={cn(
        "rounded-card border border-border border-t-4 border-t-primary bg-card p-5 shadow-card",
        bare && "border-0 border-t-4 p-0 shadow-none",
        className,
      )}
    >
      <p className="text-meta text-muted-foreground">{label}</p>
      <p className="mt-1 text-display font-semibold tabular-nums text-foreground">
        {value === null ? "—" : formatNumber(value)}
      </p>
      {period && <p className="mt-1 text-meta text-muted-foreground">{period}</p>}
    </div>
  );
}
