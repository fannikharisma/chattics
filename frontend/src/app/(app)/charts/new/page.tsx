import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";

import { ChartBuilder } from "../chart-builder";

export default async function NewChartPage({
  searchParams,
}: {
  searchParams: Promise<{ dataset?: string | string[] }>;
}) {
  const params = await searchParams;
  const dataset = Array.isArray(params.dataset)
    ? params.dataset[0]
    : params.dataset;

  return (
    <div className="mx-auto w-full max-w-[1300px]">
      <PageHeader title="New chart" />
      <Link
        href="/charts"
        className={buttonClasses({
          variant: "ghost",
          size: "sm",
          className: "-ml-3 mb-3",
        })}
      >
        ← All Charts
      </Link>
      <ChartBuilder initialDatasetId={dataset} />
    </div>
  );
}
