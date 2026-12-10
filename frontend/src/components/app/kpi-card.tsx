import { cn } from "@/lib/utils";

export function KpiCard({
  label,
  value,
  period,
  className,
}: {
  label: string;
  value: number | null;
  period?: string;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-card border border-border border-t-4 border-t-primary bg-card p-5 shadow-card",
        className,
      )}
    >
      <p className="text-meta text-muted-foreground">{label}</p>
      <p className="mt-1 text-display font-semibold tabular-nums text-foreground">
        {value === null
          ? "—"
          : new Intl.NumberFormat("en-GB", {
              maximumFractionDigits: 2,
            }).format(value)}
      </p>
      {period && <p className="mt-1 text-meta text-muted-foreground">{period}</p>}
    </div>
  );
}
