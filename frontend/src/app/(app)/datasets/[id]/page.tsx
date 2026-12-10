import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";

import { DatasetLive } from "./dataset-live";

export default async function DatasetPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;

  return (
    <div className="mx-auto w-full max-w-[1100px]">
      <PageHeader title="Datasets" />
      <Link
        href="/datasets"
        className={buttonClasses({
          variant: "ghost",
          size: "sm",
          className: "-ml-3 mb-3",
        })}
      >
        ← All Datasets
      </Link>
      <DatasetLive key={id} datasetId={id} />
    </div>
  );
}
