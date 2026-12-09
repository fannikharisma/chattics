import Link from "next/link";

import { EmptyState } from "@/components/app/empty-state";
import { buttonClasses } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ApiError } from "@/lib/api";
import { serverFetch } from "@/lib/api.server";
import type { QueryLogDetail, QueryLogPage } from "@/lib/types";

import { LocalTime } from "./local-time";
import { ResultChip, VerdictChip } from "./query-log-chips";
import { QueryLogDetailView } from "./query-log-detail";
import { QueryLogDetailPanel } from "./query-log-detail-panel";
import { QueryLogFilters } from "./query-log-filters";
import type { QueryLogSearchParams } from "./page";

const PAGE_SIZE = 50;
const VERDICTS = new Set([
  "all",
  "confirmed",
  "rejected",
  "no_answer",
  "kpi_matched",
]);
const RESULTS = new Set([
  "all",
  "succeeded",
  "succeeded_after_retry",
  "failed",
]);
const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Verdict =
  | "all"
  | "confirmed"
  | "rejected"
  | "no_answer"
  | "kpi_matched";
type Result = "all" | "succeeded" | "succeeded_after_retry" | "failed";

function first(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

function verdictFilter(value: string): Verdict {
  return VERDICTS.has(value) ? (value as Verdict) : "all";
}

function resultFilter(value: string): Result {
  return RESULTS.has(value) ? (value as Result) : "all";
}

function uuid(value: string): string | null {
  return UUID.test(value) ? value : null;
}

function pageNumber(value: string): number {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 1;
}

async function loadDetail(id: string): Promise<QueryLogDetail | null> {
  try {
    return await serverFetch<QueryLogDetail>(
      `/query-log/${encodeURIComponent(id)}`,
    );
  } catch (error) {
    if (
      error instanceof ApiError &&
      (error.status === 404 || error.status === 422)
    ) {
      return null;
    }
    throw error;
  }
}

export async function QueryLogSection({
  searchParams,
}: {
  searchParams: QueryLogSearchParams;
}) {
  const params = await searchParams;
  const search = first(params.search).trim();
  const userId = uuid(first(params.user));
  const verdict = verdictFilter(first(params.verdict));
  const result = resultFilter(first(params.result));
  const page = pageNumber(first(params.page));
  const entryId = uuid(first(params.entry));

  const base = new URLSearchParams();
  if (search) base.set("search", search);
  if (userId) base.set("user", userId);
  if (verdict !== "all") base.set("verdict", verdict);
  if (result !== "all") base.set("result", result);
  if (page > 1) base.set("page", String(page));

  const api = new URLSearchParams();
  api.set("limit", String(PAGE_SIZE));
  api.set("offset", String((page - 1) * PAGE_SIZE));
  if (search) api.set("search", search);
  if (userId) api.set("user_id", userId);
  api.set("verdict", verdict);
  api.set("result", result);

  const [resultPage, detail] = await Promise.all([
    serverFetch<QueryLogPage>(`/query-log?${api.toString()}`),
    entryId ? loadDetail(entryId) : Promise.resolve(null),
  ]);

  const filtered =
    Boolean(search) ||
    Boolean(userId) ||
    verdict !== "all" ||
    result !== "all";
  const noMatches = filtered || page > 1;
  const pages = Math.max(
    1,
    Math.ceil(resultPage.total / resultPage.limit),
  );

  function pageHref(target: number): string {
    const query = new URLSearchParams(base);
    if (target > 1) query.set("page", String(target));
    else query.delete("page");
    const text = query.toString();
    return text ? `/query-log?${text}` : "/query-log";
  }

  function entryHref(id: string): string {
    const query = new URLSearchParams(base);
    query.set("entry", id);
    return `/query-log?${query.toString()}`;
  }

  const baseText = base.toString();
  const closeHref = baseText ? `/query-log?${baseText}` : "/query-log";

  return (
    <>
      <QueryLogFilters
        initialSearch={search}
        askers={resultPage.askers}
      />

      {resultPage.items.length > 0 && (
        <p className="mt-3 text-meta text-muted-foreground">
          Showing {resultPage.offset + 1}–
          {resultPage.offset + resultPage.items.length} of{" "}
          {resultPage.total} entries
        </p>
      )}

      <div className="mt-3 overflow-hidden rounded-card border border-border bg-card">
        {resultPage.items.length === 0 ? (
          <EmptyState
            action={
              noMatches ? (
                <Link
                  href="/query-log"
                  className={buttonClasses({
                    variant: "secondary",
                    size: "sm",
                  })}
                >
                  Clear filters
                </Link>
              ) : undefined
            }
          >
            {noMatches
              ? "No entry matches."
              : "No Questions have been asked yet."}
          </EmptyState>
        ) : (
          <Table aria-label="Query Log" className="min-w-[760px]">
            <TableHeader>
              <tr>
                <TableHead>When</TableHead>
                <TableHead>Asked by</TableHead>
                <TableHead>Question</TableHead>
                <TableHead>Assumption</TableHead>
                <TableHead>Result</TableHead>
                <TableHead className="text-right">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </tr>
            </TableHeader>

            <TableBody>
              {resultPage.items.map((entry) => (
                <TableRow key={entry.id}>
                  <TableCell className="whitespace-nowrap">
                    <LocalTime iso={entry.created_at} />
                  </TableCell>

                  <TableCell>{entry.asked_by.display_name}</TableCell>

                  <TableCell className="max-w-[360px]">
                    <p className="line-clamp-2" title={entry.question}>
                      {entry.question}
                    </p>
                  </TableCell>

                  <TableCell>
                    <VerdictChip verdict={entry.verdict} />
                  </TableCell>

                  <TableCell>
                    <ResultChip result={entry.result} />
                  </TableCell>

                  <TableCell className="text-right">
                    <Link
                      href={entryHref(entry.id)}
                      scroll={false}
                      prefetch={false}
                      className={buttonClasses({
                        variant: "secondary",
                        size: "sm",
                      })}
                    >
                      Details
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>

      {pages > 1 && (
        <nav
          aria-label="Query Log pages"
          className="mt-3 flex items-center justify-end gap-2"
        >
          {page > 1 ? (
            <Link
              href={pageHref(page - 1)}
              className={buttonClasses({
                variant: "secondary",
                size: "sm",
              })}
            >
              Previous
            </Link>
          ) : (
            <span
              aria-disabled="true"
              className={buttonClasses({
                variant: "secondary",
                size: "sm",
                className: "pointer-events-none opacity-60",
              })}
            >
              Previous
            </span>
          )}

          <span className="text-meta text-muted-foreground">
            Page {page} of {pages}
          </span>

          {page < pages ? (
            <Link
              href={pageHref(page + 1)}
              className={buttonClasses({
                variant: "secondary",
                size: "sm",
              })}
            >
              Next
            </Link>
          ) : (
            <span
              aria-disabled="true"
              className={buttonClasses({
                variant: "secondary",
                size: "sm",
                className: "pointer-events-none opacity-60",
              })}
            >
              Next
            </span>
          )}
        </nav>
      )}

      {detail && (
        <QueryLogDetailPanel closeHref={closeHref}>
          <QueryLogDetailView entry={detail} />
        </QueryLogDetailPanel>
      )}
    </>
  );
}