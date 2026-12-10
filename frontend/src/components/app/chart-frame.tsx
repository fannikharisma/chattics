import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";

export function ChartFrame({
  title,
  period,
  type,
  status,
  onRetry,
  actions,
  footer,
  children,
}: {
  title: string;
  period?: string;
  type?: string;
  status?: string | null;
  onRetry?: () => void;
  actions?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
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
      <div className="mt-3 min-h-[240px]">
        {status ? (
          <div role="status" className="py-10 text-center text-muted-foreground">
            <p>{status}</p>
            {onRetry && (
              <Button
                variant="secondary"
                size="sm"
                className="mt-3"
                onClick={onRetry}
              >
                Try again
              </Button>
            )}
          </div>
        ) : (
          children
        )}
      </div>
      {footer && <div className="mt-3 text-meta text-muted-foreground">{footer}</div>}
    </section>
  );
}
