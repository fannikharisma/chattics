import { CheckCircle2 } from "lucide-react";

import {
  SheetBody,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { roleLabel } from "@/lib/menus";
import type { QueryLogDetail } from "@/lib/types";

import { CopyQueryButton } from "./copy-query-button";
import { LocalTime } from "./local-time";
import { answerLabel, ResultChip, VerdictChip } from "./query-log-chips";

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function resultSummary(entry: QueryLogDetail): string {
  if (entry.result === "failed") return "No result";
  if (entry.row_count === null) return "Succeeded";

  const rows = entry.row_count === 1 ? "1 row" : `${entry.row_count} rows`;
  if (entry.duration_ms === null) return rows;
  return `${rows} in ${formatDuration(entry.duration_ms)}`;
}

export function QueryLogDetailView({ entry }: { entry: QueryLogDetail }) {
  const queryId = `query-${entry.id}`;

  return (
    <>
      <SheetHeader>
        <SheetTitle className="break-words">{entry.question}</SheetTitle>
        <SheetDescription className="flex flex-wrap items-center gap-2">
          <ResultChip result={entry.result} />
          <VerdictChip verdict={entry.verdict} />
        </SheetDescription>
      </SheetHeader>

      <SheetBody>
        <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-3 text-sm max-sm:grid-cols-1">
          <dt className="text-muted-foreground">Asked by</dt>
          <dd className="break-words">{entry.asked_by.display_name}</dd>

          <dt className="text-muted-foreground">Email</dt>
          <dd className="break-all">{entry.asked_by.email}</dd>

          <dt className="text-muted-foreground">Role</dt>
          <dd>{roleLabel(entry.asked_by.role)}</dd>

          <dt className="text-muted-foreground">When</dt>
          <dd>
            <LocalTime iso={entry.created_at} full />
          </dd>

          <dt className="text-muted-foreground">Result</dt>
          <dd>{resultSummary(entry)}</dd>

          <dt className="text-muted-foreground">KPI used</dt>
          <dd>{entry.kpi_name ?? "None matched"}</dd>
        </dl>

        <h3 className="mt-5 text-base font-semibold text-foreground">
          Assumption
        </h3>

        {entry.assumption_text ? (
          <>
            <p className="mt-2 rounded-card bg-secondary px-4 py-3 text-sm text-secondary-foreground">
              {entry.assumption_text}
            </p>
            <p className="mt-2 text-sm text-muted-foreground">
              The User’s answer:{" "}
              <span className="font-medium text-foreground">
                {answerLabel(entry.verdict)}
              </span>
            </p>
          </>
        ) : entry.verdict === "kpi_matched" ? (
          <p className="mt-2 text-sm text-muted-foreground">
            None. The Question matched the KPI
            {entry.kpi_name ? ` “${entry.kpi_name}”` : ""}.
          </p>
        ) : (
          <p className="mt-2 text-sm text-muted-foreground">None.</p>
        )}

        {entry.trim_note && (
          <p className="mt-3 rounded-card bg-warning-bg px-4 py-3 text-sm text-warning">
            {entry.trim_note}
          </p>
        )}

        {entry.retry_note && (
          <p className="mt-3 rounded-card bg-warning-bg px-4 py-3 text-sm text-warning">
            {entry.retry_note}
          </p>
        )}

        {entry.error && (
          <p
            role="alert"
            className="mt-3 rounded-card bg-danger-bg px-4 py-3 text-sm text-destructive"
          >
            {entry.error}
          </p>
        )}

        <h3 className="mt-5 text-base font-semibold text-foreground">Query</h3>

        {entry.query_text ? (
          <>
            <pre
              id={queryId}
              tabIndex={0}
              role="region"
              aria-label="Query"
              className="mt-2 max-h-72 max-w-full overflow-auto whitespace-pre rounded-card bg-foreground px-4 py-3 font-mono text-meta text-background"
            >
              {entry.query_text}
            </pre>
            <CopyQueryButton targetId={queryId} />
          </>
        ) : (
          <p className="mt-2 text-sm text-muted-foreground">
            No Query was saved.
          </p>
        )}

        <h3 className="mt-5 text-base font-semibold text-foreground">
          Checked before running
        </h3>

        {entry.checks.length > 0 ? (
          <ul className="mt-2 space-y-2">
            {entry.checks.map((check) => (
              <li key={check.key} className="flex items-start gap-2 text-sm">
                <CheckCircle2
                  aria-hidden="true"
                  className="mt-0.5 h-4 w-4 shrink-0 text-success"
                />
                <span>
                  <span className="font-medium text-foreground">
                    {check.label}
                  </span>
                  {check.text && (
                    <span className="block text-meta text-muted-foreground">
                      {check.text}
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-muted-foreground">
            No checks were recorded.
          </p>
        )}

        <p className="mt-4 text-meta text-muted-foreground">
          Users never see this Query.
        </p>
      </SheetBody>
    </>
  );
}