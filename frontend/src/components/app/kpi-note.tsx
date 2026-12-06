export function KpiNote({ kpiName }: { kpiName: string | null }) {
  return (
    <div className="rounded-card border border-border bg-card px-4 py-3 text-base text-foreground">
      {kpiName ? (
        <>
          Used approved KPI:{" "}
          <span className="font-semibold">{kpiName}</span>.
        </>
      ) : (
        "Used an approved KPI."
      )}
    </div>
  );
}