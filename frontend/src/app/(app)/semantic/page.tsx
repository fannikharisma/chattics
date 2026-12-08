import { Suspense } from "react";
import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import { serverFetch } from "@/lib/api.server";
import { getContext } from "@/lib/session";
import type { KpiDetail, KpiSummary, SemanticTableDetail, SemanticTables } from "@/lib/types";

import { SemanticWorkspace } from "./semantic-workspace";

import { KpiWorkspace } from "./kpi-workspace";

type SearchParams = {
  tab?: string | string[];
  table?: string | string[];
  kpi?: string | string[];
};

export default function SemanticPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  return (
    <div className="mx-auto w-full max-w-[1280px]">
      <Suspense fallback={<SemanticFallback />}>
        <SemanticContent searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function SemanticContent({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const { context } = await getContext();

  if (context.identity.role === "user") {
    return (
      <>
        <PageHeader title="Semantic Layer" />
        <div className="mx-auto w-full max-w-[680px] py-16">
          <h2 className="text-3xl font-semibold tracking-tight text-foreground">
            You do not have access to this page
          </h2>
          <p className="mt-2 text-base text-muted-foreground">
            The Semantic Layer is managed by a Tenant Admin.
          </p>
          <Link
            href="/conversations"
            className={buttonClasses({
              variant: "secondary",
              className: "mt-5",
            })}
          >
            Back to Conversations
          </Link>
        </div>
      </>
    );
  }

  if (context.identity.role === "platform_admin" && !context.tenant) {
    return (
      <>
        <PageHeader title="Semantic Layer" />
        <p className="rounded-card border border-border bg-card px-6 py-7 text-center text-muted-foreground shadow-card">
          Choose a Tenant to describe its Semantic Layer.
        </p>
      </>
    );
  }

  const params = await searchParams;
  const tabParam = Array.isArray(params.tab) ? params.tab[0] : params.tab;
  const tableParam = Array.isArray(params.table)
    ? params.table[0]
    : params.table;
  const kpiParam = Array.isArray(params.kpi) ? params.kpi[0] : params.kpi;
  const tab = tabParam === "kpis" ? "kpis" : "tables";

  const data = await serverFetch<SemanticTables>("/semantic/tables");

  if (tab === "kpis") {
    const kpis = await serverFetch<KpiSummary[]>("/semantic/kpis");
    let kpiDetail: KpiDetail | null = null;
    if (kpiParam !== "new" && kpis.length > 0) {
      const selected = kpis.find((kpi) => kpi.id === kpiParam) ?? kpis[0];
      try {
        kpiDetail = await serverFetch<KpiDetail>(
          `/semantic/kpis/${selected.id}`,
        );
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 404) throw error;
      }
    }
    return (
      <KpiWorkspace
        key={kpiDetail?.id ?? "new"}
        kpis={kpis}
        detail={kpiDetail}
        tables={data.tables}
        kpiCount={data.tabs.kpis}
      />
    );
  }

  let detail: SemanticTableDetail | null = null;
  if (data.tables.length > 0) {
    const selected =
      data.tables.find((table) => table.id === tableParam) ?? data.tables[0];
    try {
      detail = await serverFetch<SemanticTableDetail>(
        `/semantic/tables/${selected.id}`,
      );
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 404) throw error;
    }
  }

  return (
    <SemanticWorkspace
      key={`${detail?.id ?? "none"}-${detail?.column_count ?? 0}`}
      data={data}
      detail={detail}
      tab={tab}
    />
  );
}

function SemanticFallback() {
  return (
    <div aria-hidden="true">
      <div className="mb-4 h-9 w-2/3 animate-pulse rounded-control bg-muted" />
      <div className="h-96 animate-pulse rounded-card border border-border bg-card" />
    </div>
  );
}