import { Suspense } from "react";

import { PageHeader } from "@/components/app/page-header";
import { serverFetch } from "@/lib/api.server";
import { getContext } from "@/lib/session";
import type { DashboardDetail, DashboardSummary } from "@/lib/types";

import { DashboardsWorkspace } from "./dashboards-workspace";

export default function DashboardsPage({
  searchParams,
}: {
  searchParams: Promise<{ dashboard?: string | string[] }>;
}) {
  return (
    <div className="mx-auto w-full max-w-[1280px]">
      <PageHeader
        title="Dashboards"
        description="Collect your Charts on private Dashboards. Only you can see them."
      />
      <Suspense fallback={<DashboardsFallback />}>
        <DashboardsSection searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function DashboardsSection({
  searchParams,
}: {
  searchParams: Promise<{ dashboard?: string | string[] }>;
}) {
  const { context } = await getContext();
  if (context.identity.role === "platform_admin" && !context.tenant) {
    return (
      <p className="rounded-card border border-border bg-card px-6 py-7 text-center text-muted-foreground shadow-card">
        Choose a Tenant to see its Dashboards.
      </p>
    );
  }

  const query = await searchParams;
  const requested = Array.isArray(query.dashboard)
    ? query.dashboard[0]
    : query.dashboard;
  const dashboards = await serverFetch<DashboardSummary[]>("/dashboards");
  const selected =
    dashboards.find((row) => row.id === requested) ?? dashboards[0] ?? null;
  const detail = selected
    ? await serverFetch<DashboardDetail>(`/dashboards/${selected.id}`)
    : null;

  return <DashboardsWorkspace dashboards={dashboards} dashboard={detail} />;
}

function DashboardsFallback() {
  return (
    <div aria-hidden="true" className="space-y-4">
      <div className="h-11 w-full animate-pulse rounded-control bg-muted" />
      <div className="h-9 w-1/3 animate-pulse rounded-control bg-muted" />
      <div className="h-64 rounded-card border border-border bg-card" />
    </div>
  );
}
