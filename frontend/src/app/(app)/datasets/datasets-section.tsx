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
import { serverFetch } from "@/lib/api.server";
import { periodLabel, savedDate } from "@/lib/format";
import type { DatasetSummary } from "@/lib/types";

import { DatasetSearch } from "./dataset-search";
import type { DatasetSearchParams } from "./page";

function first(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

function usedLabel(used: number): string {
  if (used === 0) return "Not used yet";
  return `Used in ${used} ${used === 1 ? "Chart" : "Charts"}`;
}

export async function DatasetsSection({
  searchParams,
}: {
  searchParams: DatasetSearchParams;
}) {
  const params = await searchParams;
  const search = first(params.search).trim();
  const query = search ? `?search=${encodeURIComponent(search)}` : "";
  const datasets = await serverFetch<DatasetSummary[]>(`/datasets${query}`);

  return (
    <>
      <DatasetSearch initialSearch={search} />

      <div className="mt-3 overflow-hidden rounded-card border border-border bg-card">
        {datasets.length === 0 ? (
          search ? (
            <EmptyState
              action={
                <Link
                  href="/datasets"
                  className={buttonClasses({
                    variant: "secondary",
                    size: "sm",
                  })}
                >
                  Clear search
                </Link>
              }
            >
              No Dataset matches.
            </EmptyState>
          ) : (
            <EmptyState title="No Datasets yet">
              Ask a Question in Conversations, then choose Save as Dataset on
              the result.
            </EmptyState>
          )
        ) : (
          <Table aria-label="Datasets" className="min-w-[720px]">
            <TableHeader>
              <tr>
                <TableHead>Name</TableHead>
                <TableHead>Period</TableHead>
                <TableHead>Used in</TableHead>
                <TableHead>Saved</TableHead>
                <TableHead className="text-right">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </tr>
            </TableHeader>
            <TableBody>
              {datasets.map((dataset) => (
                <TableRow key={dataset.id}>
                  <TableCell>
                    <span className="font-medium">{dataset.name}</span>
                  </TableCell>
                  <TableCell>{periodLabel(dataset.period_days)}</TableCell>
                  <TableCell>{usedLabel(dataset.used_in)}</TableCell>
                  <TableCell className="whitespace-nowrap">
                    {savedDate(dataset.saved_at)}
                  </TableCell>
                  <TableCell className="text-right">
                    <Link
                      href={`/datasets/${dataset.id}`}
                      className={buttonClasses({
                        variant: "secondary",
                        size: "sm",
                      })}
                    >
                      Open
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </>
  );
}
