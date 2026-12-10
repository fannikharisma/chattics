"use client";

import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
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
import { ApiError, apiDownload, apiFetch } from "@/lib/api";
import type { WorkbookImportResult, WorkbookIssue } from "@/lib/types";

const FALLBACK = "Something went wrong. Please try again.";
const FILENAME = "chattics-semantic-layer.xlsx";

export function WorkbookActions({
  dirty,
  onDirtyUpload,
  onOpenUpload,
}: {
  dirty: boolean;
  onDirtyUpload: () => void;
  onOpenUpload: () => void;
}) {
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setDownloading(true);
    setError(null);
    try {
      await apiDownload("/semantic/workbook", FILENAME);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : FALLBACK);
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button
          variant="secondary"
          onClick={() => void download()}
          disabled={downloading}
        >
          {downloading ? "Downloading…" : "Download workbook"}
        </Button>
        <Button
          variant="secondary"
          onClick={dirty ? onDirtyUpload : onOpenUpload}
        >
          Upload workbook
        </Button>
      </div>
      {error && (
        <p role="alert" className="text-meta text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

export function WorkbookUploadDialog({
  open,
  onOpenChange,
  onImported,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onImported: (result: WorkbookImportResult) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [issues, setIssues] = useState<WorkbookIssue[]>([]);
  const [message, setMessage] = useState<string | null>(null);

  function reset() {
    setFile(null);
    setUploading(false);
    setIssues([]);
    setMessage(null);
    if (inputRef.current) inputRef.current.value = "";
  }

  function changeOpen(next: boolean) {
    if (uploading) return;
    if (!next) reset();
    onOpenChange(next);
  }

  async function upload() {
    if (!file) return;

    setUploading(true);
    setMessage(null);
    setIssues([]);

    const data = new FormData();
    data.append("file", file);

    try {
      const imported = await apiFetch<WorkbookImportResult>(
        "/semantic/workbook",
        { method: "POST", body: data },
      );
      reset();
      onOpenChange(false);
      onImported(imported);
    } catch (caught) {
      setMessage(caught instanceof ApiError ? caught.message : FALLBACK);
      setIssues(caught instanceof ApiError ? (caught.issues ?? []) : []);
      setUploading(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Upload workbook</DialogTitle>
          <DialogDescription>
            Upload the workbook you downloaded and edited. Every row is checked
            first. Nothing is imported unless all rows pass.
          </DialogDescription>
        </DialogHeader>

        <FormField id="workbook-file" label="Workbook (.xlsx)">
          <Input
            ref={inputRef}
            id="workbook-file"
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            disabled={uploading}
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setIssues([]);
              setMessage(null);
              event.target.value = "";
            }}
          />
        </FormField>

        {file && (
          <p className="mt-2 text-meta text-muted-foreground">
            Selected: {file.name}
          </p>
        )}

        {uploading && (
          <p role="status" className="mt-3 text-sm text-muted-foreground">
            Uploading and checking every row…
          </p>
        )}

        {message && (
          <div
            role="alert"
            className="mt-4 rounded-control bg-danger-bg px-3 py-2 text-sm text-destructive"
          >
            <p>{message}</p>
            {issues.length > 0 && (
              <div className="mt-3 max-h-56 overflow-y-auto rounded-control border border-border bg-card">
                <Table aria-label="Workbook issues">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Sheet</TableHead>
                      <TableHead>Row</TableHead>
                      <TableHead>Problem</TableHead>
                      <TableHead>Suggestion</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {issues.map((issue, index) => (
                      <TableRow key={`${issue.sheet}-${issue.row}-${index}`}>
                        <TableCell>{issue.sheet}</TableCell>
                        <TableCell>{issue.row}</TableCell>
                        <TableCell>{issue.message}</TableCell>
                        <TableCell>{issue.suggestion ?? "—"}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            <p className="mt-3 text-meta">Nothing was imported.</p>
          </div>
        )}

        <DialogFooter>
          <Button
            variant="secondary"
            onClick={() => changeOpen(false)}
            disabled={uploading}
          >
            Cancel
          </Button>
          <Button
            onClick={() => void upload()}
            disabled={!file || uploading}
          >
            {uploading ? "Uploading…" : "Upload workbook"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}