"use client";

import { useEffect, useState } from "react";

import { ChartCanvas } from "@/components/app/chart-canvas";
import { ChartFrame } from "@/components/app/chart-frame";
import { KpiCard } from "@/components/app/kpi-card";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/native-select";
import { ApiError, apiFetch } from "@/lib/api";
import {
  chartTypeLabel,
  singleNumberValue,
  toEChartsOption,
} from "@/lib/charts";
import { periodLabel } from "@/lib/format";
import type { ChartData, DashboardItem } from "@/lib/types";

const WIDTHS = ["quarter", "third", "half", "full"] as const;

const WIDTH_LABEL: Record<string, string> = {
  quarter: "Quarter",
  third: "Third",
  half: "Half",
  full: "Full",
};

export function DashboardCard({
  item,
  refreshToken,
  arrange,
  isFirst,
  isLast,
  busy,
  onMove,
  onResize,
  onRemove,
  onLoaded,
}: {
  item: DashboardItem;
  refreshToken: number;
  arrange: boolean;
  isFirst: boolean;
  isLast: boolean;
  busy: boolean;
  onMove: (position: number) => void;
  onResize: (width: string) => void;
  onRemove: () => void;
  onLoaded?: () => void;
}) {
  const [data, setData] = useState<ChartData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    apiFetch<ChartData>(`/charts/${item.chart_id}/data`)
      .then((body) => {
        if (cancelled) return;
        setData(body);
        onLoaded?.();
      })
      .catch((caught) => {
        if (cancelled) return;
        setError(
          caught instanceof ApiError
            ? caught.message
            : "This Chart could not run. Please try again.",
        );
        onLoaded?.();
      });
    return () => {
      cancelled = true;
    };
  }, [item.chart_id, refreshToken, attempt, onLoaded]);

  function retry() {
    setError(null);
    setAttempt((current) => current + 1);
  }

  const option = data
    ? toEChartsOption(data.config, data.columns, data.rows)
    : null;
  const number =
    data && item.chart_type === "single_number"
      ? singleNumberValue(data.config, data.columns, data.rows)
      : null;
  const status =
    error ??
    (!data
      ? "Running live…"
      : data.rows.length === 0
        ? "No rows matched this Dataset."
        : null);

  const controls = arrange ? (
    <div className="mt-3 flex flex-wrap items-end gap-2 border-t border-border pt-3">
      <Button
        variant="secondary"
        size="sm"
        disabled={busy || isFirst}
        onClick={() => onMove(item.position - 1)}
      >
        Earlier
      </Button>
      <Button
        variant="secondary"
        size="sm"
        disabled={busy || isLast}
        onClick={() => onMove(item.position + 1)}
      >
        Later
      </Button>
      <label className="text-meta text-muted-foreground">
        Width
        <NativeSelect
          className="mt-1 h-9 w-32"
          value={item.width}
          disabled={busy}
          onChange={(event) => onResize(event.target.value)}
        >
          {WIDTHS.map((width) => (
            <option key={width} value={width}>
              {WIDTH_LABEL[width]}
            </option>
          ))}
        </NativeSelect>
      </label>
      <Button
        variant="secondary"
        size="sm"
        className="ml-auto text-destructive"
        disabled={busy}
        onClick={onRemove}
      >
        Remove
      </Button>
    </div>
  ) : null;

  if (item.chart_type === "single_number") {
    return (
      <section className="rounded-card border border-border bg-card p-4 shadow-card">
        {status ? (
          <div role="status" className="py-8 text-center text-muted-foreground">
            <p>{status}</p>
            {error && (
              <Button
                variant="secondary"
                size="sm"
                className="mt-3"
                onClick={retry}
              >
                Try again
              </Button>
            )}
          </div>
        ) : (
          <KpiCard
            bare
            label={item.chart_name}
            value={number}
            period={data ? periodLabel(data.period_days) : undefined}
          />
        )}
        {controls}
      </section>
    );
  }

  return (
    <ChartFrame
      title={item.chart_name}
      type={`${chartTypeLabel(item.chart_type)} · ${item.dataset_name}`}
      period={data ? periodLabel(data.period_days) : undefined}
      status={status}
      onRetry={error ? retry : undefined}
      footer={controls}
    >
      {option ? <ChartCanvas option={option} height={240} /> : null}
    </ChartFrame>
  );
}
