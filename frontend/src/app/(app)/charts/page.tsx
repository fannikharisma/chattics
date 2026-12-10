import Link from "next/link";
import { Suspense } from "react";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";
import { serverFetch } from "@/lib/api.server";
import type { ChartSummary } from "@/lib/types";

import { ChartsGallery } from "./charts-gallery";

export default function ChartsPage() {
  return (
    <div className="mx-auto w-full max-w-[1100px]">
      <PageHeader
        title="Charts"
        description="Charts built on your Datasets. Each one shows live data every time it opens. Only you can see them."
        actions={
          <Link href="/charts/new" className={buttonClasses()}>
            New chart
          </Link>
        }
      />
      <Suspense fallback={<ChartsFallback />}>
        <ChartsSection />
      </Suspense>
    </div>
  );
}

async function ChartsSection() {
  const charts = await serverFetch<ChartSummary[]>("/charts");
  return <ChartsGallery charts={charts} />;
}

function ChartsFallback() {
  return (
    <div aria-hidden="true" className="space-y-4">
      <div className="h-11 w-full animate-pulse rounded-control bg-muted" />
      <div className="h-64 rounded-card border border-border bg-card" />
    </div>
  );
}
