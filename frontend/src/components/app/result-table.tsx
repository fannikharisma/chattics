"use client";

import { useState } from "react";

import { EmptyState } from "@/components/app/empty-state";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { LiveTable } from "@/lib/types";

const PAGE_SIZE = 50;

function cellText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return String(value);
}

export function ResultTable({
  table,
  refreshing = false,
}: {
  table: LiveTable;
  refreshing?: boolean;
}) {
  const [page, setPage] = useState(0);
  const total = table.rows.length;
  const start = page * PAGE_SIZE;
  const visible = table.rows.slice(start, start + PAGE_SIZE);
  const pageCount = Math.ceil(total / PAGE_SIZE);

  if (table.columns.length === 0) {
    return (
      <Card>
        <EmptyState>This answer has no table.</EmptyState>
      </Card>
    );
  }

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 p-5 sm:p-6">
        <div className="min-w-0">
          <h2 className="text-xl font-semibold text-foreground">
            {table.question}
          </h2>
          <p className="mt-1 text-meta text-muted-foreground">
            {table.rowCount} {table.rowCount === 1 ? "row" : "rows"} ·{" "}
            {refreshing ? "refreshing…" : "updated just now"}
          </p>
        </div>
        <div className="flex flex-col items-end">
          <Button variant="secondary" disabled>
            Save as Dataset
          </Button>
          <p className="mt-1 text-meta text-muted-foreground">
            Saving arrives in the next ticket.
          </p>
        </div>
      </div>

      <Table>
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
  );
}