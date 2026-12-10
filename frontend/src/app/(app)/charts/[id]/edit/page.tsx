import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";

import { ChartBuilder } from "../../chart-builder";

export default async function EditChartPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ saved?: string | string[] }>;
}) {
  const { id } = await params;
  const query = await searchParams;
  const saved = Array.isArray(query.saved) ? query.saved[0] : query.saved;

  return (
    <div className="mx-auto w-full max-w-[1300px]">
      <PageHeader title="Edit chart" />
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
      <ChartBuilder key={id} chartId={id} initiallySaved={saved === "1"} />
    </div>
  );
}
