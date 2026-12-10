import { Suspense } from "react";

import { PageHeader } from "@/components/app/page-header";
import { getContext } from "@/lib/session";

import { DatasetsSection } from "./datasets-section";

export type DatasetSearchParams = Promise<{
  search?: string | string[];
}>;

export default function DatasetsPage({
  searchParams,
}: {
  searchParams: DatasetSearchParams;
}) {
  return (
    <div className="mx-auto w-full max-w-[1100px]">
      <Suspense fallback={<DatasetsFallback />}>
        <DatasetsAccess searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function DatasetsAccess({
  searchParams,
}: {
  searchParams: DatasetSearchParams;
}) {
  const { context } = await getContext();

  if (context.identity.role === "platform_admin" && !context.tenant) {
    return (
      <>
        <PageHeader title="Datasets" />
        <p className="rounded-card border border-border bg-card px-6 py-7 text-center text-muted-foreground shadow-card">
          Choose a Tenant to see its Datasets.
        </p>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Datasets"
        description="Result Tables you saved. Each one re-runs live every time you open it. Only you can see them."
      />
      <DatasetsSection searchParams={searchParams} />
    </>
  );
}

function DatasetsFallback() {
  return (
    <div aria-hidden="true" className="space-y-4">
      <div className="h-9 w-1/3 animate-pulse rounded-control bg-muted" />
      <div className="h-11 w-full animate-pulse rounded-control bg-muted" />
      <div className="h-64 rounded-card border border-border bg-card" />
    </div>
  );
}
