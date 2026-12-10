import type { ReactNode } from "react";

export function ChartFrame({
  title,
  period,
  type,
  status,
  actions,
  footer,
  children,
  bodyClassName,
}: {
  title: string;
  period?: string;
  type?: string;
  status?: string | null;
  actions?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  bodyClassName?: string;
}) {
  return (
    <section className="rounded-card border border-border bg-card p-4 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          <h2 className="text-sm font-semibold text-foreground">{title}</h2>
          {type && (
            <span className="text-meta text-muted-foreground">· {type}</span>
          )}
          {period && (
            <span className="text-meta text-muted-foreground">· {period}</span>
          )}
        </div>
        {actions}
      </div>
      <div className={bodyClassName ?? "mt-3 min-h-[240px]"}>
        {status ? (
          <p role="status" className="py-10 text-center text-muted-foreground">
            {status}
          </p>
        ) : (
          children
        )}
      </div>
      {footer && <div className="mt-3 text-meta text-muted-foreground">{footer}</div>}
    </section>
  );
}
