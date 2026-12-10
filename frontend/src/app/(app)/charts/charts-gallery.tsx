"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ChartCanvas } from "@/components/app/chart-canvas";
import { ChartFrame } from "@/components/app/chart-frame";
import { EmptyState } from "@/components/app/empty-state";
import { KpiCard } from "@/components/app/kpi-card";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button, buttonClasses } from "@/components/ui/button";
import { ApiError, apiFetch } from "@/lib/api";
import {
  chartTypeLabel,
  singleNumberValue,
  toEChartsOption,
} from "@/lib/charts";
import { periodLabel } from "@/lib/format";
import type { ChartData, ChartSummary } from "@/lib/types";

export function ChartsGallery({ charts }: { charts: ChartSummary[] }) {
  const router = useRouter();
  const [deleting, setDeleting] = useState<ChartSummary | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  async function confirmDelete() {
    if (!deleting) return;
    setBusy(true);
    setDeleteError(null);
    try {
      const result = await apiFetch<{ removed_from: string[] }>(
        `/charts/${deleting.id}`,
        { method: "DELETE" },
      );
      const name = deleting.name;
      setDeleting(null);
      setNotice(
        result.removed_from.length > 0
          ? `Deleted “${name}” and removed it from ${result.removed_from.join(", ")}.`
          : `Deleted “${name}”.`,
      );
      router.refresh();
    } catch (caught) {
      setDeleteError(
        caught instanceof ApiError
          ? caught.message
          : "This Chart could not be deleted. Please try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  if (charts.length === 0) {
    return (
      <div className="rounded-card border border-border bg-card">
        <EmptyState
          title="No Charts yet"
          action={
            <Link href="/datasets" className={buttonClasses()}>
              Go to Datasets
            </Link>
          }
        >
          Save a Dataset, then choose Make a chart.
        </EmptyState>
      </div>
    );
  }

  return (
    <>
      {notice && (
        <p
          role="status"
          className="mb-3 rounded-control bg-secondary px-3 py-2 text-sm text-secondary-foreground"
        >
          {notice}
        </p>
      )}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {charts.map((chart) => (
          <ChartPreview
            key={chart.id}
            chart={chart}
            onDelete={() => {
              setDeleteError(null);
              setDeleting(chart);
            }}
          />
        ))}
      </div>

      <AlertDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
      >
        <AlertDialogContent>
          <AlertDialogTitle>Delete “{deleting?.name}”?</AlertDialogTitle>
          <AlertDialogDescription>
            The Chart will be deleted. Its Dataset is not affected.
            {deleting && deleting.dashboards.length > 0 && (
              <>
                {" "}
                It will also be removed from{" "}
                <strong>{deleting.dashboards.join(", ")}</strong>.
              </>
            )}
          </AlertDialogDescription>
          {deleteError && (
            <p role="alert" className="mt-3 text-sm text-destructive">
              {deleteError}
            </p>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <Button
              variant="destructive"
              onClick={() => void confirmDelete()}
              disabled={busy}
            >
              {busy ? "Deleting…" : "Delete Chart"}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

function ChartPreview({
  chart,
  onDelete,
}: {
  chart: ChartSummary;
  onDelete: () => void;
}) {
  const [data, setData] = useState<ChartData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    apiFetch<ChartData>(`/charts/${chart.id}/data`)
      .then((body) => {
        if (!cancelled) setData(body);
      })
      .catch((caught) => {
        if (cancelled) return;
        setError(
          caught instanceof ApiError
            ? caught.message
            : "This Chart could not run. Please try again.",
        );
      });
    return () => {
      cancelled = true;
    };
  }, [chart.id, attempt]);

  function retry() {
    setError(null);
    setData(null);
    setAttempt((current) => current + 1);
  }

  const option = data
    ? toEChartsOption(data.config, data.columns, data.rows)
    : null;
  const number =
    data && chart.type === "single_number"
      ? singleNumberValue(data.config, data.columns, data.rows)
      : null;

  return (
    <ChartFrame
      title={chart.name}
      type={`${chartTypeLabel(chart.type)} · ${chart.dataset_name}`}
      period={data ? periodLabel(data.period_days) : undefined}
      status={
        error ??
        (!data
          ? "Running live…"
          : data.rows.length === 0
            ? "No rows matched this Dataset."
            : null)
      }
      onRetry={error ? retry : undefined}
      actions={
        <div className="flex flex-wrap gap-2">
          <Link
            href={`/charts/${chart.id}/edit`}
            className={buttonClasses({ variant: "secondary", size: "sm" })}
          >
            Edit
          </Link>
          <Button
            variant="secondary"
            size="sm"
            className="text-destructive"
            onClick={onDelete}
          >
            Delete
          </Button>
        </div>
      }
      footer={
        chart.dashboards.length > 0
          ? `On ${chart.dashboards.join(", ")}`
          : "Not on a Dashboard"
      }
    >
      {chart.type === "single_number" ? (
        <KpiCard
          bare
          label={chart.name}
          value={number}
          period={data ? periodLabel(data.period_days) : undefined}
          className="text-center"
        />
      ) : option ? (
        <ChartCanvas option={option} height={240} />
      ) : null}
    </ChartFrame>
  );
}
