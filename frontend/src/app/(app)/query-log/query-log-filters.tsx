"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { buttonClasses } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import type { QueryLogAsker } from "@/lib/types";

const VERDICTS = [
  "all",
  "confirmed",
  "rejected",
  "no_answer",
  "kpi_matched",
] as const;

const RESULTS = [
  "all",
  "succeeded",
  "succeeded_after_retry",
  "failed",
] as const;

type Verdict = (typeof VERDICTS)[number];
type Result = (typeof RESULTS)[number];

function normalizeVerdict(value: string | null): Verdict {
  return VERDICTS.includes(value as Verdict) ? (value as Verdict) : "all";
}

function normalizeResult(value: string | null): Result {
  return RESULTS.includes(value as Result) ? (value as Result) : "all";
}

function queryFor(
  search: string,
  user: string,
  verdict: Verdict,
  result: Result,
): string {
  const query = new URLSearchParams();
  if (search.trim()) query.set("search", search.trim());
  if (user) query.set("user", user);
  if (verdict !== "all") query.set("verdict", verdict);
  if (result !== "all") query.set("result", result);
  return query.toString();
}

export function QueryLogFilters({
  initialSearch,
  askers,
}: {
  initialSearch: string;
  askers: QueryLogAsker[];
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const currentSearch = params.get("search") ?? "";
  const currentVerdict = normalizeVerdict(params.get("verdict"));
  const currentResult = normalizeResult(params.get("result"));
  const rawUser = params.get("user") ?? "";
  const currentUser = askers.some((asker) => asker.id === rawUser)
    ? rawUser
    : "";

  const [search, setSearch] = useState(initialSearch);
  const lastPushed = useRef(initialSearch);

  useEffect(() => {
    if (currentSearch !== lastPushed.current) {
      setSearch(currentSearch);
    }
  }, [currentSearch]);

  useEffect(() => {
    const next = search.trim();
    if (next === currentSearch) return;

    const timer = window.setTimeout(() => {
      lastPushed.current = next;
      const query = queryFor(
        search,
        currentUser,
        currentVerdict,
        currentResult,
      );
      router.replace(query ? `${pathname}?${query}` : pathname, {
        scroll: false,
      });
    }, 250);

    return () => window.clearTimeout(timer);
  }, [
    search,
    currentSearch,
    currentUser,
    currentVerdict,
    currentResult,
    pathname,
    router,
  ]);

  function replaceFilters(
    user: string,
    verdict: Verdict,
    result: Result,
  ) {
    lastPushed.current = search.trim();
    const query = queryFor(search, user, verdict, result);
    router.replace(query ? `${pathname}?${query}` : pathname, {
      scroll: false,
    });
  }

  return (
    <div className="flex flex-wrap items-center gap-3">
      <Input
        type="search"
        aria-label="Search the Question"
        placeholder="Search the Question"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
        className="min-w-[220px] flex-1"
      />

      <div className="w-full sm:w-[190px]">
        <NativeSelect
          aria-label="Filter by User"
          value={currentUser}
          onChange={(event) =>
            replaceFilters(
              event.target.value,
              currentVerdict,
              currentResult,
            )
          }
        >
          <option value="">All Users</option>
          {askers.map((asker) => (
            <option key={asker.id} value={asker.id}>
              {asker.display_name}
            </option>
          ))}
        </NativeSelect>
      </div>

      <div className="w-full sm:w-[170px]">
        <NativeSelect
          aria-label="Filter by Assumption verdict"
          value={currentVerdict}
          onChange={(event) =>
            replaceFilters(
              currentUser,
              normalizeVerdict(event.target.value),
              currentResult,
            )
          }
        >
          <option value="all">All verdicts</option>
          <option value="confirmed">Confirmed</option>
          <option value="rejected">Rejected</option>
          <option value="no_answer">No answer</option>
          <option value="kpi_matched">KPI matched</option>
        </NativeSelect>
      </div>

      <div className="w-full sm:w-[190px]">
        <NativeSelect
          aria-label="Filter by Result"
          value={currentResult}
          onChange={(event) =>
            replaceFilters(
              currentUser,
              currentVerdict,
              normalizeResult(event.target.value),
            )
          }
        >
          <option value="all">All results</option>
          <option value="succeeded">Succeeded</option>
          <option value="succeeded_after_retry">
            Succeeded after retry
          </option>
          <option value="failed">Failed</option>
        </NativeSelect>
      </div>

      <Link
        href="/query-log"
        className={buttonClasses({ variant: "ghost", size: "sm" })}
      >
        Clear filters
      </Link>
    </div>
  );
}