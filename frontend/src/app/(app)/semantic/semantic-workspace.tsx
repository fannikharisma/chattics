"use client";

import { useCallback, useEffect, useRef, useState, type MouseEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import {
  useFieldArray,
  useForm,
  useWatch,
  type UseFormReturn,
} from "react-hook-form";
import { z } from "zod";

import { EmptyState } from "@/components/app/empty-state";
import { PageHeader } from "@/components/app/page-header";
import { SaveBar } from "@/components/app/save-bar";
import { WorkbookActions, WorkbookUploadDialog } from "@/components/app/workbook-actions";
import { StatusChip } from "@/components/app/status-chip";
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
import { NativeSelect } from "@/components/ui/native-select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, apiFetch } from "@/lib/api";
import type {
  SemanticColumn,
  SemanticTable,
  SemanticTableDetail,
  SemanticTables,
  SemanticTableUpdate,
  WorkbookImportResult,
} from "@/lib/types";
import { cn } from "@/lib/utils";

const pairSchema = z.object({
  from_column: z.string().min(1, "Choose a column."),
  to_column: z.string().min(1, "Choose a column."),
});

const joinSchema = z.object({
  to_table_id: z.string().min(1, "Choose a table."),
  pairs: z.array(pairSchema),
});

const schema = z.object({
  meaning: z.string().trim().min(1, "Add what this table is about."),
  grain: z.string().trim().min(1, "Add the Grain for this table."),
  joins: z.array(joinSchema),
  columns: z.array(
    z.object({
      column_id: z.string(),
      meaning: z.string(),
    }),
  ),
});

type Values = z.infer<typeof schema>;

type Pending = { href: string } | { upload: true };

type ColumnLoad = {
  status: "loading" | "ready" | "error";
  columns: SemanticColumn[];
};

function toValues(detail: SemanticTableDetail | null): Values {
  return {
    meaning: detail?.meaning ?? "",
    grain: detail?.grain ?? "",
    joins: (detail?.joins ?? []).map((join) => ({
      to_table_id: join.to_table_id ?? "",
      pairs:
        join.from_columns.length > 0
          ? join.from_columns.map((from, index) => ({
              from_column: from,
              to_column: join.to_columns[index] ?? "",
            }))
          : [{ from_column: "", to_column: "" }],
    })),
    columns: (detail?.columns ?? []).map((column) => ({
      column_id: column.id,
      meaning: column.meaning,
    })),
  };
}

export function SemanticWorkspace({
  data,
  detail,
  tab,
}: {
  data: SemanticTables;
  detail: SemanticTableDetail | null;
  tab: "tables" | "kpis";
}) {
  const router = useRouter();
  const [pending, setPending] = useState<Pending | null>(null);
  const [leaveOpen, setLeaveOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [joinError, setJoinError] = useState<string | null>(null);
  const [columnsError, setColumnsError] = useState<string | null>(null);
  const [columnLoads, setColumnLoads] = useState<Record<string, ColumnLoad>>(
    {},
  );
  const requestedColumns = useRef<Set<string>>(new Set());

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: toValues(detail),
    shouldFocusError: true,
  });

  const { fields: joinFields, append, remove } = useFieldArray({
    control: form.control,
    name: "joins",
  });
  const watchedJoins = useWatch({ control: form.control, name: "joins" }) ?? [];

  const dirty = form.formState.isDirty;

  useEffect(() => {
    const subscription = form.watch((_values, info) => {
      if (info.type === undefined) return;
      setFormError(null);
      setJoinError(null);
      setColumnsError(null);
      setNotice(null);
    });
    return () => subscription.unsubscribe();
  }, [form]);

  const ensureColumns = useCallback(
    async (tableId: string) => {
      if (!detail || !tableId || tableId === detail.id) return;
      if (requestedColumns.current.has(tableId)) return;
      requestedColumns.current.add(tableId);
      setColumnLoads((current) => ({
        ...current,
        [tableId]: { status: "loading", columns: [] },
      }));
      try {
        const target = await apiFetch<SemanticTableDetail>(
          `/semantic/tables/${tableId}`,
        );
        setColumnLoads((current) => ({
          ...current,
          [tableId]: { status: "ready", columns: target.columns },
        }));
      } catch {
        requestedColumns.current.delete(tableId);
        setColumnLoads((current) => ({
          ...current,
          [tableId]: { status: "error", columns: [] },
        }));
      }
    },
    [detail],
  );

  function guardNavigation(
    event: MouseEvent<HTMLAnchorElement>,
    href: string,
  ) {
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
    setPending({ href });
    setLeaveOpen(true);
  }

  function handleDirtyUpload() {
    setPending({ upload: true });
    setLeaveOpen(true);
  }

  async function onSubmit(values: Values) {
    if (!detail) return;

    setSaving(true);
    setFormError(null);
    setJoinError(null);
    setColumnsError(null);
    const action = pending;

    const body: SemanticTableUpdate = {
      meaning: values.meaning,
      grain: values.grain,
      joins: values.joins.map((join) => ({
        to_table_id: join.to_table_id,
        from_columns: join.pairs.map((pair) => pair.from_column),
        to_columns: join.pairs.map((pair) => pair.to_column),
      })),
      columns: values.columns.map((column) => ({
        column_id: column.column_id,
        meaning: column.meaning,
      })),
    };

    try {
      const saved = await apiFetch<SemanticTableDetail>(
        `/semantic/tables/${detail.id}`,
        { method: "PUT", body: JSON.stringify(body) },
      );
      form.reset(toValues(saved));
      setPending(null);
      setLeaveOpen(false);
      if (action && "href" in action) {
        router.push(action.href);
      } else if (action) {
        setUploadOpen(true);
      } else {
        setNotice(`Saved changes to ${saved.name}.`);
        router.refresh();
      }
    } catch (error) {
      setLeaveOpen(false);
      setPending(null);
      if (!(error instanceof ApiError)) {
        setFormError("Something went wrong. Please try again.");
        return;
      }
      let mapped = false;
      for (const [field, message] of Object.entries(error.fields ?? {})) {
        if (field === "meaning" || field === "grain") {
          form.setError(field, { message });
          mapped = true;
        } else if (field === "joins") {
          setJoinError(message);
          mapped = true;
        } else if (field === "columns") {
          setColumnsError(message);
          mapped = true;
        }
      }
      if (!mapped) setFormError(error.message);
    } finally {
      setSaving(false);
    }
  }

  function submitForm() {
    void form.handleSubmit(onSubmit, () => {
      setLeaveOpen(false);
      setPending(null);
    })();
  }

  function discardChanges() {
    form.reset(toValues(detail));
    const action = pending;
    setPending(null);
    setLeaveOpen(false);
    setNotice(null);
    if (action && "href" in action) {
      router.push(action.href);
    } else if (action) {
      setUploadOpen(true);
    }
  }

  async function handleImported(result: WorkbookImportResult) {
    setNotice(
      `Semantic Layer updated. ${result.tables} tables, ${result.kpis} KPIs.`,
    );

    if (detail) {
      try {
        const fresh = await apiFetch<SemanticTableDetail>(
          `/semantic/tables/${detail.id}`,
        );
        form.reset(toValues(fresh));
      } catch {
        // Keep the success notice; router.refresh still reloads the tab.
      }
    }

    router.refresh();
  }

  const tablesHref = detail ? `/semantic?table=${detail.id}` : "/semantic";
  const kpisHref = "/semantic?tab=kpis";

  const meaningError = form.formState.errors.meaning?.message;
  const grainError = form.formState.errors.grain?.message;

  return (
    <>
      <PageHeader
        title="Semantic Layer"
        description="Tell the AI what your data means: the tables, how they join, and what each column holds."
        actions={
          <WorkbookActions
            dirty={dirty}
            onDirtyUpload={handleDirtyUpload}
            onOpenUpload={() => setUploadOpen(true)}
          />
        }
      />
      <p className="-mt-2 mb-4 text-meta text-muted-foreground">
        {data.progress.described} of {data.progress.total} tables described
      </p>

      <nav
        aria-label="Semantic Layer sections"
        className="mb-4 flex gap-1 border-b border-border"
      >
        <Link
          href={tablesHref}
          onClick={(event) => guardNavigation(event, tablesHref)}
          aria-current={tab === "tables" ? "page" : undefined}
          className={cn(
            "inline-flex h-11 items-center border-b-2 px-3 text-sm transition-colors duration-150",
            tab === "tables"
              ? "border-primary font-medium text-foreground"
              : "border-transparent text-muted-foreground hover:text-foreground",
          )}
        >
          Tables and columns
        </Link>
        <Link
          href={kpisHref}
          onClick={(event) => guardNavigation(event, kpisHref)}
          aria-current={tab === "kpis" ? "page" : undefined}
          className={cn(
            "inline-flex h-11 items-center border-b-2 px-3 text-sm transition-colors duration-150",
            tab === "kpis"
              ? "border-primary font-medium text-foreground"
              : "border-transparent text-muted-foreground hover:text-foreground",
          )}
        >
          KPIs ({data.tabs.kpis})
        </Link>
      </nav>

      {notice && (
        <p
          role="status"
          className="mb-4 rounded-control bg-secondary px-3 py-2 text-sm text-secondary-foreground"
        >
          {notice}
        </p>
      )}

      {tab === "kpis" ? (
        <Card>
          <EmptyState title="KPIs are next">
            KPI definitions arrive in the next ticket. {data.tabs.kpis} saved
            so far.
          </EmptyState>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)] lg:items-start">
          <Card className="p-3">
            {data.tables.length === 0 ? (
              <EmptyState title="No tables yet">
                Test the Data Source to import its tables and columns.
              </EmptyState>
            ) : (
              <ul className="space-y-1">
                {data.tables.map((table) => {
                  const active = table.id === detail?.id;
                  const href = `/semantic?table=${table.id}`;
                  return (
                    <li key={table.id}>
                      <Link
                        href={href}
                        onClick={(event) => guardNavigation(event, href)}
                        aria-current={active ? "page" : undefined}
                        className={cn(
                          "flex min-h-11 items-center justify-between gap-2 rounded-control px-3 py-2 text-sm transition-colors duration-150",
                          active
                            ? "bg-accent font-medium text-accent-foreground"
                            : "text-foreground hover:bg-muted",
                        )}
                      >
                        <span className="truncate">{table.name}</span>
                        <span className="flex shrink-0 items-center gap-1.5 text-meta text-muted-foreground">
                          <span
                            aria-hidden="true"
                            className={cn(
                              "h-2 w-2 rounded-full",
                              table.status === "described"
                                ? "bg-success"
                                : "bg-warning",
                            )}
                          />
                          {table.status === "described"
                            ? "Described"
                            : "Needs work"}
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          <Card className="min-w-0">
            {data.tables.length === 0 ? (
              <EmptyState
                title="Start with the Data Source"
                action={
                  <Link
                    href="/data-source"
                    className={buttonClasses({ variant: "secondary" })}
                  >
                    Open Data Source
                  </Link>
                }
              >
                The Semantic Layer lists the tables found by a passing Data
                Source test.
              </EmptyState>
            ) : !detail ? (
              <EmptyState title="Choose a table">
                Pick a table from the list to describe it.
              </EmptyState>
            ) : (
              <form
                id="semantic-table-form"
                noValidate
                onSubmit={(event) => {
                  event.preventDefault();
                  submitForm();
                }}
              >
                <div className="px-4 pt-4 pb-24 sm:px-6 sm:pt-6">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <h2 className="text-2xl font-semibold text-foreground">
                      {detail.name}
                    </h2>
                    <StatusChip
                      tone={
                        detail.status === "described" ? "success" : "warning"
                      }
                    >
                      {detail.status === "described" ? "Described" : "Needs work"}
                    </StatusChip>
                  </div>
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

                  <FormField
                    id="table-meaning"
                    label="What this table is about"
                    error={
                      typeof meaningError === "string" ? meaningError : undefined
                    }
                  >
                    <Textarea
                      id="table-meaning"
                      placeholder="One sentence, in business words"
                      aria-invalid={Boolean(meaningError)}
                      aria-describedby={
                        meaningError ? "table-meaning-error" : undefined
                      }
                      {...form.register("meaning")}
                    />
                  </FormField>

                  <FormField
                    id="table-grain"
                    label="Grain"
                    help="Grain is the level of detail of one row."
                    error={
                      typeof grainError === "string" ? grainError : undefined
                    }
                  >
                    <Input
                      id="table-grain"
                      placeholder="e.g. One row per vendor per month"
                      aria-invalid={Boolean(grainError)}
                      aria-describedby={
                        grainError ? "table-grain-error" : undefined
                      }
                      {...form.register("grain")}
                    />
                  </FormField>

                  <section aria-labelledby="joins-heading" className="mt-6">
                    <h3
                      id="joins-heading"
                      className="text-xl font-semibold text-foreground"
                    >
                      Joins to other tables
                    </h3>
                    <p className="mt-1 text-meta text-muted-foreground">
                      Optional. Tell the AI how this table connects to another
                      table.
                    </p>

                    <div className="mt-3 space-y-3">
                      {joinFields.map((joinField, joinIndex) => (
                        <JoinEditor
                          key={joinField.id}
                          form={form}
                          index={joinIndex}
                          tables={data.tables}
                          currentTableId={detail.id}
                          currentColumns={detail.columns}
                          columnLoads={columnLoads}
                          ensureColumns={ensureColumns}
                          onRemove={() => {
                            setJoinError(null);
                            remove(joinIndex);
                          }}
                          onEdited={() => setJoinError(null)}
                        />
                      ))}
                    </div>

                    {joinError && (
                      <p
                        role="alert"
                        className="mt-2 text-sm text-destructive"
                      >
                        {joinError}
                      </p>
                    )}

                    <Button
                      variant="secondary"
                      size="sm"
                      className="mt-3"
                      onClick={() => {
                        setJoinError(null);
                        append({
                          to_table_id: "",
                          pairs: [{ from_column: "", to_column: "" }],
                        });
                      }}
                    >
                      <Plus aria-hidden="true" className="h-4 w-4" />
                      Add a join
                    </Button>
                  </section>

                  <section aria-labelledby="columns-heading" className="mt-6">
                    <h3
                      id="columns-heading"
                      className="text-xl font-semibold text-foreground"
                    >
                      Columns
                    </h3>
                    <p className="mt-1 text-meta text-muted-foreground">
                      {detail.columns_described} of {detail.column_count} columns
                      described.
                    </p>

                    {columnsError && (
                      <p
                        role="alert"
                        className="mt-2 text-sm text-destructive"
                      >
                        {columnsError}
                      </p>
                    )}

                    <div className="mt-3 rounded-card border border-border">
                      <Table aria-label="Table columns" className="min-w-[520px]">
                        <TableHeader>
                          <TableRow>
                            <TableHead>Column</TableHead>
                            <TableHead>What it means</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {detail.columns.map((column, index) => (
                            <TableRow key={column.id}>
                              <th
                                scope="row"
                                className="px-4 py-3 text-left font-medium text-foreground"
                              >
                                {column.name}
                              </th>
                              <TableCell>
                                <Input
                                  aria-label={`What ${column.name} means`}
                                  placeholder="What this column holds"
                                  {...form.register(
                                    `columns.${index}.meaning`,
                                  )}
                                />
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  </section>
                </div>

                <SaveBar
                  dirty={dirty}
                  saving={saving}
                  onSave={submitForm}
                  onDiscard={discardChanges}
                />
              </form>
            )}
          </Card>
        </div>
      )}

      {detail && (
        <Dialog
          open={leaveOpen}
          onOpenChange={(open) => {
            if (!open) setPending(null);
            setLeaveOpen(open);
          }}
        >
          <DialogContent
            showClose={false}
            onEscapeKeyDown={(event) => event.preventDefault()}
            onPointerDownOutside={(event) => event.preventDefault()}
          >
            <DialogHeader>
              <DialogTitle>Save your changes first</DialogTitle>
              <DialogDescription>
                {pending && "upload" in pending
                  ? `You have unsaved changes to ${detail.name}. Save them or discard them before uploading a workbook.`
                  : `You have unsaved changes to ${detail.name}. Save them or discard them before leaving this table.`}
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button
                variant="secondary"
                onClick={() => {
                  setPending(null);
                  setLeaveOpen(false);
                }}
                disabled={saving}
              >
                Cancel
              </Button>
              <Button
                variant="secondary"
                onClick={discardChanges}
                disabled={saving}
              >
                Discard changes
              </Button>
              <Button onClick={submitForm} disabled={saving}>
                {saving ? "Saving…" : "Save table"}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
      <WorkbookUploadDialog
        open={uploadOpen}
        onOpenChange={setUploadOpen}
        onImported={(result) => void handleImported(result)}
      />
    </>
  );
}

function JoinEditor({
  form,
  index,
  tables,
  currentTableId,
  currentColumns,
  columnLoads,
  ensureColumns,
  onRemove,
  onEdited,
}: {
  form: UseFormReturn<Values>;
  index: number;
  tables: SemanticTable[];
  currentTableId: string;
  currentColumns: SemanticColumn[];
  columnLoads: Record<string, ColumnLoad>;
  ensureColumns: (tableId: string) => Promise<void>;
  onRemove: () => void;
  onEdited: () => void;
}) {
  const { fields: pairFields, append, remove } = useFieldArray({
    control: form.control,
    name: `joins.${index}.pairs`,
  });
  const targetId =
    useWatch({ control: form.control, name: `joins.${index}.to_table_id` }) ??
    "";
  const targetLoad = targetId ? columnLoads[targetId] : undefined;
  const targetColumns =
    targetId === currentTableId
      ? currentColumns
      : targetLoad?.status === "ready"
        ? targetLoad.columns
        : [];

  useEffect(() => {
    if (targetId) void ensureColumns(targetId);
  }, [targetId, ensureColumns]);

  let hint: string | null = null;
  if (!targetId) {
    hint = "Choose a table first.";
  } else if (targetId !== currentTableId) {
    if (!targetLoad || targetLoad.status === "loading") {
      hint = "Loading columns…";
    } else if (targetLoad.status === "error") {
      hint = "Could not load columns for this table.";
    } else if (targetLoad.columns.length === 0) {
      hint = "This table has no columns.";
    }
  }

  const targetError =
    form.formState.errors.joins?.[index]?.to_table_id?.message;

  return (
    <div className="rounded-card border border-border p-3">
      <div className="flex items-end gap-2">
        <div className="min-w-0 flex-1">
          <FormField
            id={`join-${index}-table`}
            label="Joins to table"
            error={
              typeof targetError === "string" ? targetError : undefined
            }
          >
            <NativeSelect
              id={`join-${index}-table`}
              value={targetId}
              aria-invalid={Boolean(targetError)}
              aria-describedby={
                targetError ? `join-${index}-table-error` : undefined
              }
              onChange={(event) => {
                const next = event.target.value;
                form.setValue(`joins.${index}.to_table_id`, next, {
                  shouldDirty: true,
                  shouldValidate: true,
                });
                const nextPairs = form
                  .getValues(`joins.${index}.pairs`)
                  .map((pair) => ({ ...pair, to_column: "" }));
                form.setValue(`joins.${index}.pairs`, nextPairs, {
                  shouldDirty: true,
                });
                onEdited();
                if (next) void ensureColumns(next);
              }}
            >
              <option value="">Choose a table…</option>
              {tables.map((table) => (
                <option key={table.id} value={table.id}>
                  {table.name}
                </option>
              ))}
            </NativeSelect>
          </FormField>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Remove join ${index + 1}`}
          onClick={onRemove}
        >
          <Trash2 aria-hidden="true" className="h-5 w-5" />
        </Button>
      </div>

      {pairFields.map((pairField, pairIndex) => {
        const fromError =
          form.formState.errors.joins?.[index]?.pairs?.[pairIndex]?.from_column
            ?.message;
        const toError =
          form.formState.errors.joins?.[index]?.pairs?.[pairIndex]?.to_column
            ?.message;

        return (
          <div
            key={pairField.id}
            className="mt-3 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-start"
          >
            <FormField
              id={`join-${index}-pair-${pairIndex}-from`}
              label="From column"
              error={
                typeof fromError === "string" ? fromError : undefined
              }
            >
              <NativeSelect
                id={`join-${index}-pair-${pairIndex}-from`}
                aria-invalid={Boolean(fromError)}
                aria-describedby={
                  fromError
                    ? `join-${index}-pair-${pairIndex}-from-error`
                    : undefined
                }
                {...form.register(
                  `joins.${index}.pairs.${pairIndex}.from_column`,
                )}
              >
                <option value="">Choose a column…</option>
                {currentColumns.map((column) => (
                  <option key={column.id} value={column.name}>
                    {column.name}
                  </option>
                ))}
              </NativeSelect>
            </FormField>

            <FormField
              id={`join-${index}-pair-${pairIndex}-to`}
              label="To column"
              help={hint ?? undefined}
              error={typeof toError === "string" ? toError : undefined}
            >
              <NativeSelect
                id={`join-${index}-pair-${pairIndex}-to`}
                disabled={targetColumns.length === 0}
                aria-invalid={Boolean(toError)}
                aria-describedby={
                  toError
                    ? `join-${index}-pair-${pairIndex}-to-error`
                    : undefined
                }
                {...form.register(`joins.${index}.pairs.${pairIndex}.to_column`)}
              >
                <option value="">{hint ?? "Choose a column…"}</option>
                {targetColumns.map((column) => (
                  <option key={column.id} value={column.name}>
                    {column.name}
                  </option>
                ))}
              </NativeSelect>
            </FormField>

            <div className="sm:pt-7">
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Remove column pair ${pairIndex + 1}`}
                disabled={pairFields.length <= 1}
                onClick={() => remove(pairIndex)}
              >
                <Trash2 aria-hidden="true" className="h-5 w-5" />
              </Button>
            </div>
          </div>
        );
      })}

      <Button
        variant="ghost"
        size="sm"
        className="mt-2"
        onClick={() => append({ from_column: "", to_column: "" })}
      >
        <Plus aria-hidden="true" className="h-4 w-4" />
        Add column pair
      </Button>
    </div>
  );
}