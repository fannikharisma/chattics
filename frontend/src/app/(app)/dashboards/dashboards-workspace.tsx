"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { EmptyState } from "@/components/app/empty-state";
import { LayoutSuggestionCard } from "@/components/app/layout-suggestion-card";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ApiError, apiFetch } from "@/lib/api";
import { savedDate } from "@/lib/format";
import type {
  ChartSummary,
  DashboardDetail,
  DashboardItem,
  DashboardSummary,
  LayoutSuggestion,
} from "@/lib/types";
import { cn } from "@/lib/utils";

import { DashboardCard } from "./dashboard-card";
import { DashboardNameDialog } from "./dashboard-name-dialog";

const KPI_SPAN: Record<string, string> = {
  quarter: "col-span-6 md:col-span-3",
  third: "col-span-6 md:col-span-4",
  half: "col-span-6 md:col-span-6",
  full: "col-span-6 md:col-span-12",
};
const CHART_SPAN: Record<string, string> = {
  quarter: "col-span-12 md:col-span-3",
  third: "col-span-12 md:col-span-4",
  half: "col-span-12 md:col-span-6",
  full: "col-span-12 md:col-span-12",
};

export function DashboardsWorkspace({
  dashboards,
  dashboard,
}: {
  dashboards: DashboardSummary[];
  dashboard: DashboardDetail | null;
}) {
  const router = useRouter();
  const [newOpen, setNewOpen] = useState(false);
  const [renameOpen, setRenameOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [arrange, setArrange] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [suggesting, setSuggesting] = useState(false);
  const pendingRefreshes = useRef(0);
  const [suggestion, setSuggestion] = useState<LayoutSuggestion | null>(null);
  const [undoLayout, setUndoLayout] = useState<
    { item_id: string; position: number; width: string }[] | null
  >(null);

  function showError(caught: unknown, fallback: string) {
    setError(caught instanceof ApiError ? caught.message : fallback);
  }

  async function updateItem(itemId: string, body: Record<string, unknown>) {
    if (!dashboard) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch(`/dashboards/${dashboard.id}/items/${itemId}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      router.refresh();
    } catch (caught) {
      showError(caught, "This Chart could not be moved. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function removeItem(itemId: string) {
    if (!dashboard) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch(`/dashboards/${dashboard.id}/items/${itemId}`, {
        method: "DELETE",
      });
      setNotice("Chart removed from this Dashboard. It is still in Charts.");
      router.refresh();
    } catch (caught) {
      showError(caught, "This Chart could not be removed. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function deleteDashboard() {
    if (!dashboard) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch(`/dashboards/${dashboard.id}`, { method: "DELETE" });
      setDeleteOpen(false);
      router.push("/dashboards");
      router.refresh();
    } catch (caught) {
      showError(caught, "This Dashboard could not be deleted. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function suggestLayout() {
    if (!dashboard) return;
    setBusy(true);
    setSuggesting(true);
    setError(null);
    setUndoLayout(null);
    try {
      setSuggestion(
        await apiFetch<LayoutSuggestion>(
          `/dashboards/${dashboard.id}/suggest-layout`,
          { method: "POST" },
        ),
      );
    } catch (caught) {
      showError(
        caught,
        "A layout could not be suggested. Please try again.",
      );
    } finally {
      setBusy(false);
      setSuggesting(false);
    }
  }

  function refreshAll(count: number) {
    pendingRefreshes.current = count;
    setNotice(count === 0 ? "Updated just now." : "Running live…");
    setRefreshToken((current) => current + 1);
  }

  const oneCardLoaded = useCallback(() => {
    if (pendingRefreshes.current === 0) return;
    pendingRefreshes.current -= 1;
    if (pendingRefreshes.current === 0) setNotice("Updated just now.");
  }, []);

  async function applyLayout(
    layout: { item_id: string; position: number; width: string }[],
    restore: boolean,
  ) {
    if (!dashboard) return;
    setBusy(true);
    setError(null);
    try {
      for (const row of layout) {
        await apiFetch(`/dashboards/${dashboard.id}/items/${row.item_id}`, {
          method: "PATCH",
          body: JSON.stringify({ position: row.position, width: row.width }),
        });
      }
      setNotice(restore ? "Layout restored." : "Layout applied.");
      router.refresh();
    } catch (caught) {
      showError(caught, "The layout could not be applied. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function applySuggestion() {
    if (!dashboard || !suggestion) return;
    setUndoLayout(
      dashboard.items.map((item) => ({
        item_id: item.item_id,
        position: item.position,
        width: item.width,
      })),
    );
    await applyLayout(
      suggestion.items.map((row) => ({
        item_id: row.item_id,
        position: row.position,
        width: row.width,
      })),
      false,
    );
  }

  const tabs = dashboards.map((row) => ({
    ...row,
    href: `/dashboards?dashboard=${row.id}`,
  }));

  return (
    <>
      <nav
        aria-label="Dashboards"
        className="flex flex-wrap items-center gap-1 border-b border-border"
      >
        {tabs.map((tab) => {
          const current = tab.id === dashboard?.id;
          return (
            <Link
              key={tab.id}
              href={tab.href}
              aria-current={current ? "page" : undefined}
              className={cn(
                "inline-flex h-11 items-center rounded-t-control px-3 text-sm font-medium transition-colors",
                current
                  ? "border-b-2 border-primary text-foreground"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              {tab.name}
            </Link>
          );
        })}
        <Button
          variant="ghost"
          size="sm"
          className="ml-auto"
          onClick={() => setNewOpen(true)}
        >
          + New Dashboard
        </Button>
      </nav>

      {notice && (
        <p
          role="status"
          className="mt-3 rounded-control bg-secondary px-3 py-2 text-sm text-secondary-foreground"
        >
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {error}
        </p>
      )}

      {dashboards.length === 0 || !dashboard ? (
        <div className="mt-4 rounded-card border border-border bg-card">
          <EmptyState
            title="No Dashboards yet"
            action={
              <Button onClick={() => setNewOpen(true)}>
                + New Dashboard
              </Button>
            }
          >
            Create one to collect your Charts.
          </EmptyState>
        </div>
      ) : (
        <div className="mt-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-2xl font-semibold text-foreground">
                {dashboard.name}
              </h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Updated {savedDate(dashboard.updated_at)} ·{" "}
                {dashboard.items.length}{" "}
                {dashboard.items.length === 1 ? "Chart" : "Charts"} · Only you
                can see this
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {arrange ? (
                <>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setRenameOpen(true)}
                  >
                    Rename
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    className="text-destructive"
                    onClick={() => setDeleteOpen(true)}
                  >
                    Delete Dashboard
                  </Button>
                  <Button size="sm" onClick={() => setArrange(false)}>
                    Done
                  </Button>
                </>
              ) : (
                <>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => refreshAll(dashboard.items.length)}
                  >
                    Refresh
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void suggestLayout()}
                    disabled={busy || dashboard.items.length === 0}
                  >
                    Suggest layout
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setAddOpen(true)}
                  >
                    Add a chart
                  </Button>
                  <Button size="sm" onClick={() => setArrange(true)}>
                    Arrange
                  </Button>
                </>
              )}
            </div>
          </div>

          {suggesting && (
            <p role="status" className="mt-4 text-sm text-muted-foreground">
              Looking at your Charts…
            </p>
          )}

          {suggestion && (
            <div className="mt-4">
              <LayoutSuggestionCard
                suggestion={suggestion}
                busy={busy}
                canUndo={undoLayout !== null}
                onApply={() => void applySuggestion()}
                onDismiss={() => {
                  setSuggestion(null);
                  setUndoLayout(null);
                }}
                onUndo={() => {
                  if (!undoLayout) return;
                  void applyLayout(undoLayout, true).then(() => {
                    setUndoLayout(null);
                    setSuggestion(null);
                  });
                }}
              />
            </div>
          )}

          {dashboard.items.length === 0 ? (
            <div className="mt-4 rounded-card border border-border bg-card">
              <EmptyState
                title="No Charts on this Dashboard"
                action={
                  <Button onClick={() => setAddOpen(true)}>Add a chart</Button>
                }
              >
                Pick Charts you already saved to fill it.
              </EmptyState>
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-12 gap-4">
              {dashboard.items.map((item, index) => (
                <div
                  key={item.item_id}
                  className={
                    item.chart_type === "single_number"
                      ? KPI_SPAN[item.width] ?? "col-span-6 md:col-span-6"
                      : CHART_SPAN[item.width] ?? "col-span-12 md:col-span-6"
                  }
                >
                  <DashboardCard
                    item={item}
                    refreshToken={refreshToken}
                    arrange={arrange}
                    isFirst={index === 0}
                    isLast={index === dashboard.items.length - 1}
                    busy={busy}
                    onMove={(position) =>
                      void updateItem(item.item_id, { position })
                    }
                    onResize={(width) =>
                      void updateItem(item.item_id, { width })
                    }
                    onRemove={() => void removeItem(item.item_id)}
                    onLoaded={oneCardLoaded}
                  />
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <DashboardNameDialog
        mode="create"
        open={newOpen}
        onOpenChange={setNewOpen}
        onCreated={(created) => {
          router.push(`/dashboards?dashboard=${created.id}`);
          router.refresh();
        }}
      />
      {dashboard && (
        <DashboardNameDialog
          mode="rename"
          open={renameOpen}
          onOpenChange={setRenameOpen}
          dashboard={{ id: dashboard.id, name: dashboard.name }}
        />
      )}

      {dashboard && (
        <AddChartDialog
          dashboard={dashboard}
          open={addOpen}
          onOpenChange={setAddOpen}
          onAdded={() => {
            setAddOpen(false);
            setNotice("Chart added to this Dashboard.");
            router.refresh();
          }}
        />
      )}

      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent>
          <AlertDialogTitle>
            Delete “{dashboard?.name}”?
          </AlertDialogTitle>
          <AlertDialogDescription>
            The Dashboard will be deleted. Its Charts are kept and stay in
            Charts.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <Button
              variant="destructive"
              onClick={() => void deleteDashboard()}
              disabled={busy}
            >
              {busy ? "Deleting…" : "Delete Dashboard"}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

function AddChartDialog({
  dashboard,
  open,
  onOpenChange,
  onAdded,
}: {
  dashboard: DashboardDetail;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAdded: () => void;
}) {
  const [charts, setCharts] = useState<ChartSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    apiFetch<ChartSummary[]>("/charts")
      .then((rows) => {
        if (!cancelled) setCharts(rows);
      })
      .catch((caught) => {
        if (cancelled) return;
        setError(
          caught instanceof ApiError
            ? caught.message
            : "Your Charts could not be listed. Please try again.",
        );
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  function changeOpen(next: boolean) {
    if (next) {
      setCharts(null);
      setError(null);
    }
    onOpenChange(next);
  }

  const onDashboard = new Set(
    dashboard.items.map((item: DashboardItem) => item.chart_id),
  );
  const available = (charts ?? []).filter((chart) => !onDashboard.has(chart.id));

  async function add(chart: ChartSummary) {
    setAdding(chart.id);
    setError(null);
    try {
      await apiFetch(`/dashboards/${dashboard.id}/items`, {
        method: "POST",
        body: JSON.stringify({ chart_id: chart.id }),
      });
      onAdded();
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "This Chart could not be added. Please try again.",
      );
    } finally {
      setAdding(null);
    }
  }

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add a chart</DialogTitle>
          <DialogDescription>
            Your Charts that are not on this Dashboard yet.
          </DialogDescription>
        </DialogHeader>
        {error && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        )}
        {charts === null && !error && (
          <p role="status" className="mt-3 text-sm text-muted-foreground">
            Loading your Charts…
          </p>
        )}
        {charts !== null && available.length === 0 && (
          <p className="mt-3 text-sm text-muted-foreground">
            All your Charts are already on this Dashboard.
          </p>
        )}
        {available.length > 0 && (
          <ul className="mt-3 divide-y divide-border rounded-control border border-border">
            {available.map((chart) => (
              <li
                key={chart.id}
                className="flex items-center justify-between gap-3 px-3 py-3"
              >
                <span className="text-sm">
                  <span className="block font-medium text-foreground">
                    {chart.name}
                  </span>
                  <span className="text-meta text-muted-foreground">
                    {chart.dataset_name} · {chart.dashboards.length} Dashboard
                    {chart.dashboards.length === 1 ? "" : "s"}
                  </span>
                </span>
                <Button
                  size="sm"
                  onClick={() => void add(chart)}
                  disabled={adding !== null}
                >
                  {adding === chart.id ? "Adding…" : "Add"}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </DialogContent>
    </Dialog>
  );
}
