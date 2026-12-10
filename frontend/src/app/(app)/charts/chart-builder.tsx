"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ChartCanvas } from "@/components/app/chart-canvas";
import { ChartFrame } from "@/components/app/chart-frame";
import { KpiCard } from "@/components/app/kpi-card";
import { Button, buttonClasses } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { ApiError, apiFetch } from "@/lib/api";
import {
  chartTypeLabel,
  singleNumberValue,
  toEChartsOption,
  type ChartConfig,
  type ChartType,
} from "@/lib/charts";
import { periodLabel } from "@/lib/format";
import type {
  ChartDetail,
  ChartSuggestion,
  DatasetDetail,
  DatasetSummary,
} from "@/lib/types";

const TYPES: ChartType[] = ["bar", "line", "pie", "single_number"];

function emptyConfig(type: ChartType): ChartConfig {
  return type === "single_number"
    ? { type, number_mode: "first" }
    : { type };
}

export function ChartBuilder({
  chartId,
  initialDatasetId,
  initiallySaved = false,
}: {
  chartId?: string;
  initialDatasetId?: string;
  initiallySaved?: boolean;
}) {
  const router = useRouter();
  const [datasets, setDatasets] = useState<DatasetSummary[] | null>(null);
  const [datasetId, setDatasetId] = useState("");
  const [name, setName] = useState("");
  const [config, setConfig] = useState<ChartConfig>(emptyConfig("bar"));
  const [suggestion, setSuggestion] = useState<ChartSuggestion | null>(null);
  const [live, setLive] = useState<DatasetDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(
    initiallySaved
      ? "Saved. Add it to a Dashboard from Dashboards."
      : null,
  );

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [all, chart] = await Promise.all([
          apiFetch<DatasetSummary[]>("/datasets"),
          chartId
            ? apiFetch<ChartDetail>(`/charts/${chartId}`)
            : Promise.resolve(null),
        ]);
        if (cancelled) return;
        setDatasets(all);
        const chosen =
          chart?.dataset_id ?? initialDatasetId ?? all[0]?.id ?? "";
        setDatasetId(chosen);
        const dataset = all.find((row) => row.id === chosen);
        setName(chart?.name ?? dataset?.name ?? "");
        if (chosen) {
          const [suggested, data] = await Promise.all([
            suggest(chosen),
            apiFetch<DatasetDetail>(`/datasets/${chosen}`),
          ]);
          if (cancelled) return;
          setSuggestion(suggested);
          setConfig(chart?.config ?? suggested.config);
          setLive(data);
        }
      } catch (caught) {
        if (cancelled) return;
        setError(
          caught instanceof ApiError
            ? caught.message
            : "This Chart could not be opened. Please try again.",
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
    // The page supplies these once; the form owns changes after that.
  }, [chartId, initialDatasetId]);

  async function suggest(id: string): Promise<ChartSuggestion> {
    return apiFetch<ChartSuggestion>("/charts/suggest", {
      method: "POST",
      body: JSON.stringify({ dataset_id: id }),
    });
  }

  async function changeDataset(id: string) {
    if (!id || id === datasetId) return;
    const previous = datasets?.find((row) => row.id === datasetId);
    const next = datasets?.find((row) => row.id === id);
    setDatasetId(id);
    if (
      next &&
      previous &&
      name.trim().toLocaleLowerCase() === previous.name.toLocaleLowerCase()
    ) {
      setName(next.name);
    }
    setLive(null);
    setLoading(true);
    setError(null);
    setSaveError(null);
    try {
      const [suggested, data] = await Promise.all([
        suggest(id),
        apiFetch<DatasetDetail>(`/datasets/${id}`),
      ]);
      setSuggestion(suggested);
      setConfig(suggested.config);
      setLive(data);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "This Dataset could not run. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  }

  async function reload() {
    if (!datasetId) return;
    setLoading(true);
    setError(null);
    try {
      setLive(await apiFetch<DatasetDetail>(`/datasets/${datasetId}`));
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "This Dataset could not run. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  }

  function changeType(type: ChartType) {
    setConfig(
      suggestion?.config.type === type
        ? { ...suggestion.config }
        : emptyConfig(type),
    );
  }

  function update(part: Partial<ChartConfig>) {
    setConfig((current) => ({ ...current, ...part }));
  }

  async function save() {
    const title = name.trim();
    if (!title) {
      setNameError("Enter a title.");
      return;
    }
    if (!datasetId) return;
    setSaving(true);
    setSaveError(null);
    setNameError(null);
    try {
      if (chartId) {
        await apiFetch<ChartDetail>(`/charts/${chartId}`, {
          method: "PUT",
          body: JSON.stringify({ name: title, dataset_id: datasetId, config }),
        });
        setNotice("Saved. Add it to a Dashboard from Dashboards.");
        router.refresh();
      } else {
        const created = await apiFetch<ChartDetail>("/charts", {
          method: "POST",
          body: JSON.stringify({
            dataset_id: datasetId,
            name: title,
            config,
          }),
        });
        router.push(`/charts/${created.id}/edit?saved=1`);
      }
    } catch (caught) {
      if (caught instanceof ApiError) {
        const field = caught.fields?.name ?? caught.fields?.config;
        if (caught.fields?.name) setNameError(caught.fields.name);
        else setSaveError(field ?? caught.message);
      } else {
        setSaveError("This Chart could not be saved. Please try again.");
      }
    } finally {
      setSaving(false);
    }
  }

  const columns = live?.columns ?? [];
  const selectedDataset = datasets?.find((row) => row.id === datasetId);

  if (datasets !== null && datasets.length === 0) {
    return (
      <div className="rounded-card border border-border bg-card p-6 text-center">
        <p className="text-muted-foreground">
          A Chart needs a saved Dataset. Save one first.
        </p>
        <Link href="/datasets" className={buttonClasses({ className: "mt-3" })}>
          Go to Datasets
        </Link>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[380px_1fr]">
      <div className="rounded-card border border-border bg-card p-5">
        <FormField
          id="chart-dataset"
          label="Dataset"
          help="The Chart shows live data every time it opens."
        >
          <NativeSelect
            id="chart-dataset"
            value={datasetId}
            onChange={(event) => void changeDataset(event.target.value)}
            disabled={!datasets}
          >
            {(datasets ?? []).map((dataset) => (
              <option key={dataset.id} value={dataset.id}>
                {dataset.name}
              </option>
            ))}
          </NativeSelect>
        </FormField>

        <FormField id="chart-type" label="Chart type">
          <NativeSelect
            id="chart-type"
            value={config.type}
            onChange={(event) => changeType(event.target.value as ChartType)}
          >
            {TYPES.map((type) => (
              <option key={type} value={type}>
                {chartTypeLabel(type)}
              </option>
            ))}
          </NativeSelect>
        </FormField>

        {suggestion && (
          <div className="mt-3 rounded-control border border-border bg-secondary px-3 py-2 text-sm text-secondary-foreground">
            <p>
              <span className="font-medium">Suggested by AI:</span>{" "}
              {chartTypeLabel(suggestion.type)}. {suggestion.reason}
            </p>
            {suggestion.type !== config.type && (
              <Button
                variant="secondary"
                size="sm"
                className="mt-2"
                onClick={() => setConfig({ ...suggestion.config })}
              >
                Use suggestion
              </Button>
            )}
          </div>
        )}

        <FormField id="chart-title" label="Title" error={nameError ?? undefined}>
          <Input
            id="chart-title"
            autoComplete="off"
            value={name}
            aria-invalid={Boolean(nameError)}
            aria-describedby={nameError ? "chart-title-error" : undefined}
            onChange={(event) => {
              setName(event.target.value);
              if (nameError) setNameError(null);
            }}
          />
        </FormField>

        {(config.type === "bar" || config.type === "line") && (
          <>
            <FormField id="chart-x" label="Horizontal">
              <AxisSelect
                id="chart-x"
                columns={columns}
                value={config.x ?? ""}
                onChange={(value) => update({ x: value })}
              />
            </FormField>
            <FormField id="chart-y" label="Vertical">
              <AxisSelect
                id="chart-y"
                columns={columns}
                value={config.y ?? ""}
                onChange={(value) => update({ y: value })}
              />
            </FormField>
          </>
        )}

        {config.type === "pie" && (
          <>
            <FormField id="chart-slices" label="Slices">
              <AxisSelect
                id="chart-slices"
                columns={columns}
                value={config.slices ?? ""}
                onChange={(value) => update({ slices: value })}
              />
            </FormField>
            <FormField id="chart-slice-size" label="Slice size">
              <AxisSelect
                id="chart-slice-size"
                columns={columns}
                value={config.slice_size ?? ""}
                onChange={(value) => update({ slice_size: value })}
              />
            </FormField>
          </>
        )}

        {config.type === "single_number" && (
          <>
            <FormField id="chart-number" label="Number to show">
              <NativeSelect
                id="chart-number"
                value={config.y ?? ""}
                onChange={(event) =>
                  update({ y: event.target.value || undefined })
                }
              >
                <option value="">First number in each row</option>
                {columns.map((column) => (
                  <option key={column} value={column}>
                    {column}
                  </option>
                ))}
              </NativeSelect>
            </FormField>
            <FormField id="chart-mode" label="Show">
              <NativeSelect
                id="chart-mode"
                value={config.number_mode ?? "first"}
                onChange={(event) =>
                  update({
                    number_mode: event.target.value as "first" | "total",
                  })
                }
              >
                <option value="first">First row</option>
                <option value="total">Total</option>
              </NativeSelect>
            </FormField>
          </>
        )}

        {notice && (
          <p
            role="status"
            className="mt-4 rounded-control bg-secondary px-3 py-2 text-sm text-secondary-foreground"
          >
            {notice}{" "}
            <Link href="/dashboards" className="text-primary underline">
              Go to Dashboards
            </Link>
          </p>
        )}
        {saveError && (
          <p role="alert" className="mt-4 text-sm text-destructive">
            {saveError}
          </p>
        )}

        <div className="mt-5 flex flex-wrap gap-2">
          <Button
            onClick={() => void save()}
            disabled={saving || !datasetId || !name.trim()}
          >
            {saving ? "Saving…" : "Save Chart"}
          </Button>
          <Link
            href="/charts"
            className={buttonClasses({ variant: "secondary" })}
          >
            Cancel
          </Link>
        </div>
      </div>

      <div>
        <Preview
          config={config}
          name={name || "Preview"}
          datasetName={selectedDataset?.name}
          live={live}
          loading={loading}
          error={error}
          onRetry={() => void reload()}
        />
      </div>
    </div>
  );
}

function AxisSelect({
  id,
  columns,
  value,
  onChange,
}: {
  id: string;
  columns: string[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <NativeSelect
      id={id}
      value={value}
      onChange={(event) => onChange(event.target.value)}
    >
      <option value="">Choose a column</option>
      {columns.map((column) => (
        <option key={column} value={column}>
          {column}
        </option>
      ))}
    </NativeSelect>
  );
}

function Preview({
  config,
  name,
  datasetName,
  live,
  loading,
  error,
  onRetry,
}: {
  config: ChartConfig;
  name: string;
  datasetName?: string;
  live: DatasetDetail | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}) {
  if (error) {
    return (
      <ChartFrame
        title={name}
        type={chartTypeLabel(config.type)}
        status={error}
        onRetry={onRetry}
      >
        {null}
      </ChartFrame>
    );
  }
  if (loading || !live) {
    return (
      <ChartFrame
        title={name}
        type={chartTypeLabel(config.type)}
        status="Running live…"
      >
        {null}
      </ChartFrame>
    );
  }

  const period = periodLabel(live.period_days);
  if (config.type === "single_number") {
    return (
      <KpiCard
        label={name}
        value={singleNumberValue(config, live.columns, live.rows)}
        period={period}
      />
    );
  }

  const option = toEChartsOption(config, live.columns, live.rows);
  const empty = live.rows.length === 0;
  return (
    <ChartFrame
      title={name}
      type={`${chartTypeLabel(config.type)}${
        datasetName ? ` · ${datasetName}` : ""
      }`}
      period={period}
      status={empty ? "No rows matched this Dataset." : null}
    >
      {option && <ChartCanvas option={option} height={320} />}
    </ChartFrame>
  );
}
