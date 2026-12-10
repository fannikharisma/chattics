"use client";

import Link from "next/link";
import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { ResultTable } from "@/components/app/result-table";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { ApiError, apiFetch } from "@/lib/api";
import { periodLabel, savedDate } from "@/lib/format";
import type { DatasetDetail, DatasetSummary } from "@/lib/types";

function usedLabel(used: number): string {
  if (used === 0) return "Not used yet";
  return `Used in ${used} ${used === 1 ? "Chart" : "Charts"}`;
}

export function DatasetLive({ datasetId }: { datasetId: string }) {
  const router = useRouter();
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [renameOpen, setRenameOpen] = useState(false);
  const [renameName, setRenameName] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    apiFetch<DatasetDetail>(`/datasets/${datasetId}`)
      .then((data) => {
        if (!cancelled) setDataset(data);
      })
      .catch((caught) => {
        if (cancelled) return;
        setError(
          caught instanceof ApiError
            ? caught.message
            : "This Dataset could not be opened. Please try again.",
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId]);

  async function refresh() {
    setRefreshing(true);
    setError(null);
    try {
      setDataset(await apiFetch<DatasetDetail>(`/datasets/${datasetId}`));
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "This Dataset could not be refreshed. Please try again.",
      );
    } finally {
      setRefreshing(false);
    }
  }

  function openRename() {
    if (!dataset) return;
    setRenameName(dataset.name);
    setRenameError(null);
    setRenameOpen(true);
  }

  async function submitRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = renameName.trim();
    if (!trimmed) {
      setRenameError("Enter a name.");
      return;
    }
    setRenaming(true);
    setRenameError(null);
    try {
      const updated = await apiFetch<DatasetSummary>(
        `/datasets/${datasetId}`,
        {
          method: "PATCH",
          body: JSON.stringify({ name: trimmed }),
        },
      );
      setDataset((current) =>
        current ? { ...current, name: updated.name } : current,
      );
      setRenameOpen(false);
      setNotice(`Renamed to “${updated.name}”.`);
      router.refresh();
    } catch (caught) {
      if (caught instanceof ApiError) {
        setRenameError(caught.fields?.name ?? caught.message);
      } else {
        setRenameError("That name could not be saved. Please try again.");
      }
    } finally {
      setRenaming(false);
    }
  }

  function openDelete() {
    setDeleteError(null);
    setDeleteOpen(true);
  }

  async function confirmDelete() {
    setDeleting(true);
    setDeleteError(null);
    try {
      await apiFetch(`/datasets/${datasetId}`, { method: "DELETE" });
      router.push("/datasets");
      router.refresh();
    } catch (caught) {
      setDeleteError(
        caught instanceof ApiError
          ? caught.message
          : "This Dataset could not be deleted. Please try again.",
      );
      if (caught instanceof ApiError && caught.code === "dataset_in_use") {
        await refresh();
      }
    } finally {
      setDeleting(false);
    }
  }

  if (loading) {
    return (
      <Card>
        <p role="status" className="p-5 text-base text-muted-foreground">
          Running live…
        </p>
      </Card>
    );
  }

  if (!dataset) {
    return (
      <Card>
        <div className="p-5 sm:p-6">
          <p role="alert" className="text-sm text-destructive">
            {error ?? "This Dataset could not be found."}
          </p>
          <Link
            href="/datasets"
            className={buttonClasses({
              variant: "secondary",
              className: "mt-4",
            })}
          >
            Back to Datasets
          </Link>
        </div>
      </Card>
    );
  }

  const blocked = dataset.used_in > 0;

  return (
    <>
      <Card className="mb-4">
        <div className="p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h2 className="text-2xl font-semibold text-foreground">
              {dataset.name}
            </h2>
            <div className="flex flex-wrap gap-2">
              <Link
                href={`/charts?dataset=${dataset.id}`}
                className={buttonClasses()}
              >
                Make a chart
              </Link>
              <Button variant="secondary" onClick={openRename}>
                Rename
              </Button>
              <Button
                variant="secondary"
                onClick={() => void refresh()}
                disabled={refreshing}
              >
                {refreshing ? "Refreshing…" : "Refresh"}
              </Button>
              <Button
                variant="secondary"
                className="text-destructive"
                onClick={openDelete}
              >
                Delete
              </Button>
            </div>
          </div>

          {notice && (
            <p
              role="status"
              className="mt-4 rounded-control bg-secondary px-3 py-2 text-sm text-secondary-foreground"
            >
              {notice}
            </p>
          )}
          {error && (
            <p role="alert" className="mt-4 text-sm text-destructive">
              {error}
            </p>
          )}

          <dl className="mt-4 grid grid-cols-[110px_1fr] gap-x-3 gap-y-3 text-sm max-sm:grid-cols-1">
            <dt className="text-muted-foreground">Question</dt>
            <dd>{dataset.question}</dd>
            <dt className="text-muted-foreground">Period</dt>
            <dd>
              {periodLabel(dataset.period_days)}{" "}
              <span className="text-meta text-muted-foreground">
                (moves forward every time it runs)
              </span>
            </dd>
            <dt className="text-muted-foreground">Saved</dt>
            <dd>{savedDate(dataset.saved_at)}</dd>
            <dt className="text-muted-foreground">Used in</dt>
            <dd>
              {usedLabel(dataset.used_in)}
              {blocked && (
                <ul className="mt-1 list-disc pl-5 text-meta text-muted-foreground">
                  {dataset.charts.map((chart) => (
                    <li key={chart.id}>
                      {chart.name}
                      {chart.dashboards.length > 0
                        ? ` (on ${chart.dashboards.join(", ")})`
                        : " (not on a Dashboard)"}
                    </li>
                  ))}
                </ul>
              )}
            </dd>
          </dl>
        </div>
      </Card>

      <ResultTable
        table={{
          messageId: dataset.id,
          question: dataset.question,
          columns: dataset.columns,
          rows: dataset.rows,
          rowCount: dataset.row_count,
        }}
        refreshing={refreshing}
        showQuestion={false}
      />

      <Dialog open={renameOpen} onOpenChange={setRenameOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Rename Dataset</DialogTitle>
            <DialogDescription>
              Names are unique to you. An empty name is not allowed.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={submitRename} noValidate>
            <FormField
              id="rename-dataset"
              label="Name"
              error={renameError ?? undefined}
            >
              <Input
                id="rename-dataset"
                autoComplete="off"
                value={renameName}
                aria-invalid={Boolean(renameError)}
                aria-describedby={
                  renameError ? "rename-dataset-error" : undefined
                }
                onChange={(event) => setRenameName(event.target.value)}
              />
            </FormField>
            <DialogFooter>
              <Button
                variant="secondary"
                onClick={() => setRenameOpen(false)}
                disabled={renaming}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={renaming}>
                {renaming ? "Saving…" : "Save name"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent>
          <AlertDialogTitle>
            {blocked ? "This Dataset is in use" : `Delete “${dataset.name}”?`}
          </AlertDialogTitle>
          {blocked ? (
            <>
              <AlertDialogDescription>
                It is used by {dataset.used_in}{" "}
                {dataset.used_in === 1 ? "Chart" : "Charts"}:
              </AlertDialogDescription>
              <ul className="mt-2 list-disc pl-5 text-sm">
                {dataset.charts.map((chart) => (
                  <li key={chart.id}>
                    <Link
                      href={`/charts?chart=${chart.id}`}
                      className="text-primary underline"
                    >
                      {chart.name}
                    </Link>
                    {chart.dashboards.length > 0
                      ? ` (on ${chart.dashboards.join(", ")})`
                      : " (not on a Dashboard)"}
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-sm text-muted-foreground">
                Delete or change those Charts first.
              </p>
            </>
          ) : (
            <AlertDialogDescription>
              It will be removed from your Datasets. No Chart uses it.
            </AlertDialogDescription>
          )}

          {deleteError && (
            <p role="alert" className="mt-3 text-sm text-destructive">
              {deleteError}
            </p>
          )}

          <AlertDialogFooter>
            <AlertDialogCancel>
              {blocked ? "Close" : "Cancel"}
            </AlertDialogCancel>
            {!blocked && (
              <Button
                variant="destructive"
                onClick={() => void confirmDelete()}
                disabled={deleting}
              >
                {deleting ? "Deleting…" : "Delete Dataset"}
              </Button>
            )}
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
