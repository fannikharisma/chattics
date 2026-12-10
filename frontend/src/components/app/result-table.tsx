"use client";

import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { EmptyState } from "@/components/app/empty-state";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ApiError } from "@/lib/api";
import type { LiveTable } from "@/lib/types";

const PAGE_SIZE = 50;

const saveSchema = z.object({
  name: z.string().trim().min(1, "Enter a name."),
});

type SaveValues = z.infer<typeof saveSchema>;

function cellText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return String(value);
}

export function ResultTable({
  table,
  refreshing = false,
  showQuestion = true,
  onSave,
}: {
  table: LiveTable;
  refreshing?: boolean;
  showQuestion?: boolean;
  onSave?: (name: string) => Promise<void>;
}) {
  const [page, setPage] = useState(0);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<SaveValues>({
    resolver: zodResolver(saveSchema),
    defaultValues: { name: "" },
  });
  const nameError = form.formState.errors.name?.message;

  const total = table.rows.length;
  const start = page * PAGE_SIZE;
  const visible = table.rows.slice(start, start + PAGE_SIZE);
  const pageCount = Math.ceil(total / PAGE_SIZE);

  function openSave() {
    form.reset({ name: "" });
    setFormError(null);
    setSaveOpen(true);
  }

  async function submitSave(values: SaveValues) {
    if (!onSave) return;

    setSaving(true);
    setFormError(null);
    try {
      await onSave(values.name);
      setSaved(true);
      setSaveOpen(false);
    } catch (error) {
      if (error instanceof ApiError) {
        const field = error.fields?.name;
        if (field) form.setError("name", { message: field });
        else setFormError(error.message);
      } else {
        setFormError("Something went wrong. Please try again.");
      }
    } finally {
      setSaving(false);
    }
  }

  if (table.columns.length === 0) {
    return (
      <Card>
        <EmptyState>This answer has no table.</EmptyState>
      </Card>
    );
  }

  return (
    <>
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-start justify-between gap-3 p-5 sm:p-6">
          <div className="min-w-0">
            {showQuestion && (
              <h2 className="text-xl font-semibold text-foreground">
                {table.question}
              </h2>
            )}
            <p className="mt-1 text-meta text-muted-foreground">
              {table.rowCount} {table.rowCount === 1 ? "row" : "rows"} ·{" "}
              {refreshing ? "refreshing…" : "updated just now"}
            </p>
          </div>
          {onSave && (
            <div className="flex flex-col items-end">
              <Button
                variant="secondary"
                disabled={saved || saving}
                onClick={openSave}
              >
                {saved ? "Saved to Datasets" : "Save as Dataset"}
              </Button>
            </div>
          )}
        </div>

        <Table aria-label="Result table">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {table.columns.map((column) => (
                <TableHead key={column}>{column}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {visible.map((row, rowIndex) => (
              <TableRow key={start + rowIndex}>
                {row.map((value, columnIndex) => (
                  <TableCell
                    key={columnIndex}
                    className={
                      typeof value === "number"
                        ? "text-right tabular-nums"
                        : undefined
                    }
                  >
                    {cellText(value)}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>

        {pageCount > 1 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border p-4 text-sm text-muted-foreground">
            <span>
              {start + 1}–{Math.min(start + PAGE_SIZE, total)} of {total}
            </span>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={page === 0}
                onClick={() => setPage((current) => current - 1)}
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= pageCount - 1}
                onClick={() => setPage((current) => current + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>

      <Dialog open={saveOpen} onOpenChange={setSaveOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Save as Dataset</DialogTitle>
            <DialogDescription>
              Give this Result Table a name. It stays private to you and
              re-runs live every time you open it.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={form.handleSubmit(submitSave)} noValidate>
            <FormField
              id="dataset-name"
              label="Name"
              error={nameError}
            >
              <Input
                id="dataset-name"
                autoComplete="off"
                aria-invalid={Boolean(nameError)}
                aria-describedby={
                  nameError ? "dataset-name-error" : undefined
                }
                {...form.register("name")}
              />
            </FormField>

            {formError && (
              <p role="alert" className="mt-3 text-sm text-destructive">
                {formError}
              </p>
            )}

            <DialogFooter>
              <Button
                variant="secondary"
                onClick={() => setSaveOpen(false)}
                disabled={saving}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={saving}>
                {saving ? "Saving…" : "Save Dataset"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
