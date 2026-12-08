"use client";

import { useEffect, useState, type MouseEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { PageHeader } from "@/components/app/page-header";
import { SaveBar } from "@/components/app/save-bar";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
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
import { NativeSelect } from "@/components/ui/native-select";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, apiFetch } from "@/lib/api";
import { GRAINS, GRAIN_LABELS, PERIOD_CHOICES, kpiReading } from "@/lib/kpi-reading";
import type {
  KpiDetail,
  KpiSummary,
  KpiWrite,
  SemanticTable,
  SemanticTableDetail,
} from "@/lib/types";
import { cn } from "@/lib/utils";

const TABLES_HREF = "/semantic";
const KPIS_HREF = "/semantic?tab=kpis";
const NEW_HREF = "/semantic?tab=kpis&kpi=new";

const SCALAR_FIELDS = [
  "name",
  "grain",
  "formula",
  "time_column",
  "default_period_days",
] as const;

type ScalarField = (typeof SCALAR_FIELDS)[number];

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name for this KPI."),
  also_called: z.string(),
  description: z.string(),
  grain: z.string().min(1, "Choose what to compare at."),
  time_column: z.string().trim().min(1, "Choose the time column."),
  formula: z.string().trim().min(1, "Describe the formula in plain words."),
  default_period_days: z.string(),
  unit: z.string(),
  inputs: z
    .array(
      z.object({
        source: z.string().min(1, "Choose a source for this input."),
        label: z.string().trim().min(1, "Give this input a name."),
      }),
    )
    .min(1, "Add at least one input."),
  rules: z.array(z.object({ text: z.string() })),
});

type Values = z.infer<typeof schema>;

function toValues(detail: KpiDetail | null): Values {
  return {
    name: detail?.name ?? "",
    also_called: detail?.also_called ?? "",
    description: detail?.description ?? "",
    grain: detail?.grain ?? "",
    time_column: detail?.time_column ?? "",
    formula: detail?.formula ?? "",
    default_period_days: detail?.default_period_days
      ? String(detail.default_period_days)
      : "",
    unit: detail?.unit ?? "",
    inputs: (detail?.inputs ?? []).map((input) => ({
      source: `${input.source_type}:${input.source_ref}`,
      label: input.label,
    })),
    rules: (detail?.rules ?? []).map((text) => ({ text })),
  };
}

type ColumnSource = { id: string; name: string; table: string };

export function KpiWorkspace({
  kpis,
  detail,
  tables,
  kpiCount,
}: {
  kpis: KpiSummary[];
  detail: KpiDetail | null;
  tables: SemanticTable[];
  kpiCount: number;
}) {
  const router = useRouter();
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [inputsError, setInputsError] = useState<string | null>(null);
  const [pendingHref, setPendingHref] = useState<string | null>(null);
  const [leaveOpen, setLeaveOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteBlocked, setDeleteBlocked] = useState<string | null>(null);
  const [columnsFailed, setColumnsFailed] = useState(false);

  const [columns, setColumns] = useState<ColumnSource[]>(() =>
    (detail?.inputs ?? [])
      .filter((input) => input.source_type === "column")
      .map((input) => ({
        id: input.source_ref,
        name: input.source_name,
        table: "",
      })),
  );

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: toValues(detail),
    shouldFocusError: true,
  });

  const inputsArray = useFieldArray({ control: form.control, name: "inputs" });
  const rulesArray = useFieldArray({ control: form.control, name: "rules" });

  const dirty = form.formState.isDirty;
  const watched = useWatch({ control: form.control }) as Partial<Values>;
  const current: Values = { ...toValues(detail), ...watched };
  const reading = kpiReading(current, sourceName);

  useEffect(() => {
    let active = true;
    Promise.all(
      tables.map((table) =>
        apiFetch<SemanticTableDetail>(`/semantic/tables/${table.id}`),
      ),
    )
      .then((details) => {
        if (!active) return;
        setColumns(
          details.flatMap((table) =>
            table.columns.map((column) => ({
              id: column.id,
              name: column.name,
              table: table.name,
            })),
          ),
        );
      })
      .catch(() => {
        if (active) setColumnsFailed(true);
      });
    return () => {
      active = false;
    };
  }, [tables]);

  function sourceName(source: string): string {
    const [type, id] = source.split(":");
    if (type === "column") {
      return columns.find((column) => column.id === id)?.name ?? "";
    }
    if (type === "kpi") {
      return kpis.find((kpi) => kpi.id === id)?.name ?? "";
    }
    return "";
  }

  function navigate(href: string) {
    if (dirty) {
      setPendingHref(href);
      setLeaveOpen(true);
      return;
    }
    router.push(href);
  }

  function guardLink(event: MouseEvent<HTMLAnchorElement>, href: string) {
    if (
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey ||
      event.button !== 0
    ) {
      return;
    }
    if (!dirty) return;
    event.preventDefault();
    setPendingHref(href);
    setLeaveOpen(true);
  }

  function payload(values: Values): KpiWrite {
    return {
      name: values.name.trim(),
      also_called: values.also_called.trim() || null,
      description: values.description.trim() || null,
      grain: values.grain,
      time_column: values.time_column.trim(),
      formula: values.formula.trim(),
      default_period_days: values.default_period_days
        ? Number(values.default_period_days)
        : null,
      unit: values.unit.trim() || null,
      inputs: values.inputs.map((input) => {
        const [type, id] = input.source.split(":");
        return {
          source_type: type as "column" | "kpi",
          source_ref: id,
          label: input.label.trim(),
        };
      }),
      rules: values.rules.map((rule) => rule.text.trim()).filter(Boolean),
    };
  }

  function applyError(error: unknown) {
    if (!(error instanceof ApiError)) {
      setFormError("Something went wrong. Please try again.");
      return;
    }
    let mapped = false;
    for (const [field, message] of Object.entries(error.fields ?? {})) {
      if (field === "inputs") {
        setInputsError(message);
        mapped = true;
      } else if ((SCALAR_FIELDS as readonly string[]).includes(field)) {
        form.setError(field as ScalarField, { message });
        mapped = true;
      }
    }
    if (!mapped) setFormError(error.message);
  }

  async function onSubmit(values: Values) {
    setSaving(true);
    setFormError(null);
    setInputsError(null);
    setNotice(null);
    const body = payload(values);
    try {
      const saved = detail
        ? await apiFetch<KpiDetail>(`/semantic/kpis/${detail.id}`, {
            method: "PUT",
            body: JSON.stringify(body),
          })
        : await apiFetch<KpiDetail>("/semantic/kpis", {
            method: "POST",
            body: JSON.stringify(body),
          });
      form.reset(toValues(saved));
      setNotice(`Saved ${saved.name}.`);
      setLeaveOpen(false);
      if (pendingHref) {
        router.push(pendingHref);
      } else if (!detail) {
        router.push(`/semantic?tab=kpis&kpi=${saved.id}`);
      } else {
        router.refresh();
      }
      setPendingHref(null);
    } catch (error) {
      applyError(error);
      setLeaveOpen(false);
      setPendingHref(null);
    } finally {
      setSaving(false);
    }
  }

  function submitForm() {
    void form.handleSubmit(onSubmit, () => {
      setLeaveOpen(false);
      setPendingHref(null);
    })();
  }

  function discard() {
    form.reset(toValues(detail));
    setFormError(null);
    setInputsError(null);
    setNotice(null);
    const next = pendingHref;
    setPendingHref(null);
    setLeaveOpen(false);
    if (next) router.push(next);
  }

  async function confirmDelete() {
    if (!detail) return;
    setDeleting(true);
    try {
      await apiFetch<void>(`/semantic/kpis/${detail.id}`, { method: "DELETE" });
      setDeleteOpen(false);
      router.push(KPIS_HREF);
    } catch (error) {
      setDeleteBlocked(
        error instanceof ApiError
          ? error.message
          : "Something went wrong. Please try again.",
      );
    } finally {
      setDeleting(false);
    }
  }

  const columnOptions = columns.map((column) => ({
    value: `column:${column.id}`,
    label: column.table ? `${column.table}.${column.name}` : column.name,
  }));
  const kpiOptions = kpis
    .filter((kpi) => kpi.id !== detail?.id)
    .map((kpi) => ({ value: `kpi:${kpi.id}`, label: kpi.name }));

  const inputsErrors = form.formState.errors.inputs as
    | { message?: string; root?: { message?: string } }
    | undefined;
  const inputsArrayError = inputsErrors?.root?.message ?? inputsErrors?.message;
  const inputRowErrors = form.formState.errors.inputs as
    | Array<{
        source?: { message?: string };
        label?: { message?: string };
      }>
    | undefined;

  return (
    <>
      <PageHeader
        title="Semantic Layer"
        description="Define the business indicators the AI should use, and see exactly how it will read each one."
      />

      <nav
        aria-label="Semantic Layer sections"
        className="mb-4 flex gap-1 border-b border-border"
      >
        <Link
          href={TABLES_HREF}
          onClick={(event) => guardLink(event, TABLES_HREF)}
          className="inline-flex h-11 items-center border-b-2 border-transparent px-3 text-sm text-muted-foreground transition-colors duration-150 hover:text-foreground"
        >
          Tables and columns
        </Link>
        <Link
          href={KPIS_HREF}
          onClick={(event) => guardLink(event, KPIS_HREF)}
          aria-current="page"
          className={cn(
            "inline-flex h-11 items-center border-b-2 border-primary px-3 text-sm font-medium text-foreground",
          )}
        >
          KPIs ({kpiCount})
        </Link>
      </nav>

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="min-w-[240px] flex-1">
          <FormField id="kpi-picker" label="KPI">
            <NativeSelect
              id="kpi-picker"
              value={detail?.id ?? "new"}
              onChange={(event) =>
                navigate(
                  event.target.value === "new"
                    ? NEW_HREF
                    : `${KPIS_HREF}&kpi=${event.target.value}`,
                )
              }
            >
              <option value="new">New KPI</option>
              {kpis.map((kpi) => (
                <option key={kpi.id} value={kpi.id}>
                  {kpi.name}
                </option>
              ))}
            </NativeSelect>
          </FormField>
        </div>
        <Button
          variant="secondary"
          onClick={() => {
            if (detail) navigate(NEW_HREF);
          }}
        >
          New KPI
        </Button>
      </div>

      {notice && (
        <p
          role="status"
          className="mb-4 rounded-control bg-secondary px-3 py-2 text-sm text-secondary-foreground"
        >
          {notice}
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start">
        <Card className="min-w-0">
          <form
            id="kpi-form"
            noValidate
            onSubmit={(event) => {
              event.preventDefault();
              submitForm();
            }}
          >
            <div className="px-4 pt-4 sm:px-6 sm:pt-6">
              <h2 className="text-2xl font-semibold text-foreground">
                {detail?.name || "New KPI"}
              </h2>
              <p className="mt-1 text-meta text-muted-foreground">
                Changes take effect when you save.
              </p>

              {formError && (
                <p
                  role="alert"
                  className="mt-4 rounded-control bg-danger-bg px-3 py-2 text-sm text-destructive"
                >
                  {formError}
                </p>
              )}
              {(inputsError || inputsArrayError) && (
                <p
                  role="alert"
                  className="mt-4 rounded-control bg-danger-bg px-3 py-2 text-sm text-destructive"
                >
                  {inputsError ?? inputsArrayError}
                </p>
              )}

              <FormField
                id="kpi-name"
                label="Name"
                error={form.formState.errors.name?.message}
              >
                <Input
                  id="kpi-name"
                  placeholder="e.g. On-time delivery rate"
                  aria-invalid={Boolean(form.formState.errors.name)}
                  {...form.register("name")}
                />
              </FormField>

              <FormField id="kpi-also" label="Also called">
                <Input
                  id="kpi-also"
                  placeholder="Other names people use, separated by commas"
                  {...form.register("also_called")}
                />
              </FormField>

              <FormField id="kpi-description" label="Description">
                <Input
                  id="kpi-description"
                  placeholder="One sentence, in business words"
                  {...form.register("description")}
                />
              </FormField>

              <div className="grid gap-x-4 sm:grid-cols-2">
                <FormField
                  id="kpi-grain"
                  label="Compare at (Grain)"
                  error={form.formState.errors.grain?.message}
                >
                  <NativeSelect
                    id="kpi-grain"
                    aria-invalid={Boolean(form.formState.errors.grain)}
                    {...form.register("grain")}
                  >
                    <option value="">Choose…</option>
                    {GRAINS.map((grain) => (
                      <option key={grain} value={grain}>
                        {GRAIN_LABELS[grain]}
                      </option>
                    ))}
                  </NativeSelect>
                </FormField>

                <FormField
                  id="kpi-time"
                  label="Time column"
                  error={form.formState.errors.time_column?.message}
                >
                  <Input
                    id="kpi-time"
                    placeholder="e.g. month"
                    aria-invalid={Boolean(form.formState.errors.time_column)}
                    {...form.register("time_column")}
                  />
                </FormField>
              </div>

              <FormField
                id="kpi-formula"
                label="Formula"
                help="In plain words, no SQL. The AI reads this."
                error={form.formState.errors.formula?.message}
              >
                <Textarea
                  id="kpi-formula"
                  placeholder="e.g. Count of deliveries received after the promised date"
                  aria-invalid={Boolean(form.formState.errors.formula)}
                  {...form.register("formula")}
                />
              </FormField>

              <div className="grid gap-x-4 sm:grid-cols-2">
                <FormField
                  id="kpi-period"
                  label="Default period"
                  error={form.formState.errors.default_period_days?.message}
                >
                  <NativeSelect
                    id="kpi-period"
                    aria-invalid={Boolean(
                      form.formState.errors.default_period_days,
                    )}
                    {...form.register("default_period_days")}
                  >
                    <option value="">Use the Grain&apos;s default</option>
                    {PERIOD_CHOICES.map((choice) => (
                      <option key={choice.days} value={choice.days}>
                        {choice.label}
                      </option>
                    ))}
                  </NativeSelect>
                </FormField>

                <FormField id="kpi-unit" label="Unit">
                  <Input
                    id="kpi-unit"
                    placeholder="e.g. %, USD, Count"
                    {...form.register("unit")}
                  />
                </FormField>
              </div>

              <section aria-labelledby="kpi-inputs-heading" className="mt-6">
                <h3
                  id="kpi-inputs-heading"
                  className="text-xl font-semibold text-foreground"
                >
                  Inputs
                </h3>
                <p className="mt-1 text-meta text-muted-foreground">
                  What the formula uses: a column, or another KPI.
                </p>
                {columnsFailed && (
                  <p className="mt-1 text-meta text-destructive">
                    Columns could not be loaded. Reopen the screen to try again.
                  </p>
                )}

                <div className="mt-3 space-y-3">
                  {inputsArray.fields.map((field, index) => {
                    const rowErrors = inputRowErrors?.[index];
                    return (
                      <div key={field.id}>
                        <div className="grid gap-2 sm:grid-cols-[1.4fr_1fr_44px]">
                          <NativeSelect
                            aria-label={`Source for input ${index + 1}`}
                            aria-invalid={Boolean(rowErrors?.source)}
                            {...form.register(`inputs.${index}.source`)}
                          >
                            <option value="">Choose…</option>
                            <optgroup label="Columns">
                              {columnOptions.map((option) => (
                                <option key={option.value} value={option.value}>
                                  {option.label}
                                </option>
                              ))}
                            </optgroup>
                            <optgroup label="Other KPIs">
                              {kpiOptions.map((option) => (
                                <option key={option.value} value={option.value}>
                                  {option.label}
                                </option>
                              ))}
                            </optgroup>
                          </NativeSelect>
                          <Input
                            aria-label={`Name of input ${index + 1}`}
                            placeholder="Name, e.g. Forecast value"
                            aria-invalid={Boolean(rowErrors?.label)}
                            {...form.register(`inputs.${index}.label`)}
                          />
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={`Remove input ${index + 1}`}
                            onClick={() => inputsArray.remove(index)}
                          >
                            <Trash2 aria-hidden="true" className="h-4 w-4" />
                          </Button>
                        </div>
                        {(rowErrors?.source?.message || rowErrors?.label?.message) && (
                          <p role="alert" className="mt-1 text-meta text-destructive">
                            {rowErrors.source?.message ?? rowErrors.label?.message}
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>

                <Button
                  variant="secondary"
                  size="sm"
                  className="mt-3"
                  onClick={() => inputsArray.append({ source: "", label: "" })}
                >
                  <Plus aria-hidden="true" className="h-4 w-4" />
                  Add an input
                </Button>
              </section>

              <section aria-labelledby="kpi-rules-heading" className="mt-6">
                <h3
                  id="kpi-rules-heading"
                  className="text-xl font-semibold text-foreground"
                >
                  Rules
                </h3>
                <p className="mt-1 text-meta text-muted-foreground">
                  Plain sentences about edge cases, for example how to treat
                  missing data.
                </p>

                <div className="mt-3 space-y-3">
                  {rulesArray.fields.map((field, index) => (
                    <div key={field.id} className="flex gap-2">
                      <Input
                        aria-label={`Rule ${index + 1}`}
                        placeholder="e.g. A missing side counts as 0."
                        {...form.register(`rules.${index}.text`)}
                      />
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Remove rule ${index + 1}`}
                        onClick={() => rulesArray.remove(index)}
                      >
                        <Trash2 aria-hidden="true" className="h-4 w-4" />
                      </Button>
                    </div>
                  ))}
                </div>

                <Button
                  variant="secondary"
                  size="sm"
                  className="mt-3"
                  onClick={() => rulesArray.append({ text: "" })}
                >
                  <Plus aria-hidden="true" className="h-4 w-4" />
                  Add a rule
                </Button>
              </section>
            </div>

            {detail && (
              <div className="px-4 pb-2 sm:px-6">
                <Button
                  variant="ghost"
                  className="text-destructive hover:bg-danger-bg"
                  onClick={() => {
                    setDeleteBlocked(null);
                    setDeleteOpen(true);
                  }}
                >
                  Delete KPI
                </Button>
              </div>
            )}

            <SaveBar
              dirty={dirty}
              saving={saving}
              onSave={submitForm}
              onDiscard={discard}
              saveLabel="Save KPI"
            />
          </form>
        </Card>

        <Card className="p-5 lg:sticky lg:top-4">
          <h2 className="text-xl font-semibold text-foreground">
            How the AI will read this
          </h2>
          <p className="mt-3 whitespace-pre-wrap text-sm text-foreground">
            {reading}
          </p>
          <p className="mt-4 text-meta text-muted-foreground">
            The AI sees this text and never your data rows.
          </p>
        </Card>
      </div>

      <Dialog open={leaveOpen} onOpenChange={setLeaveOpen}>
        <DialogContent
          showClose={false}
          onEscapeKeyDown={(event) => event.preventDefault()}
          onPointerDownOutside={(event) => event.preventDefault()}
        >
          <DialogHeader>
            <DialogTitle>Save your changes first</DialogTitle>
            <DialogDescription>
              You have unsaved changes to {detail?.name ?? "this KPI"}. Save them
              or discard them before leaving.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="secondary"
              onClick={() => {
                setPendingHref(null);
                setLeaveOpen(false);
              }}
              disabled={saving}
            >
              Cancel
            </Button>
            <Button variant="secondary" onClick={discard} disabled={saving}>
              Discard changes
            </Button>
            <Button onClick={submitForm} disabled={saving}>
              {saving ? "Saving…" : "Save KPI"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <AlertDialogContent>
          <AlertDialogTitle>
            {deleteBlocked ? "This KPI is in use" : `Delete “${detail?.name ?? ""}”?`}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {deleteBlocked
              ? deleteBlocked
              : "Users will no longer be able to ask about it. Saved Datasets and Charts are not changed."}
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deleting}>
              {deleteBlocked ? "Close" : "Cancel"}
            </AlertDialogCancel>
            {!deleteBlocked && (
              <AlertDialogAction
                disabled={deleting}
                onClick={(event) => {
                  event.preventDefault();
                  void confirmDelete();
                }}
              >
                {deleting ? "Deleting…" : "Delete KPI"}
              </AlertDialogAction>
            )}
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}