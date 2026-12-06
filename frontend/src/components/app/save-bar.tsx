"use client";

import { StatusChip } from "@/components/app/status-chip";
import { Button } from "@/components/ui/button";

export function SaveBar({
  dirty,
  saving,
  onSave,
  onDiscard,
  saveLabel = "Save table",
}: {
  dirty: boolean;
  saving: boolean;
  onSave: () => void;
  onDiscard: () => void;
  saveLabel?: string;
}) {
  return (
    <div className="sticky bottom-0 z-10 rounded-b-card border-t border-border bg-card px-4 py-4 shadow-card sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          {dirty && <StatusChip tone="warning">Unsaved changes</StatusChip>}
        </div>
        <div className="flex flex-wrap gap-3">
          <Button
            variant="secondary"
            onClick={onDiscard}
            disabled={!dirty || saving}
          >
            Discard changes
          </Button>
          <Button onClick={onSave} disabled={!dirty || saving}>
            {saving ? "Saving…" : saveLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}