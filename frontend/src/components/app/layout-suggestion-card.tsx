import { Button } from "@/components/ui/button";
import type { LayoutSuggestion } from "@/lib/types";
import { cn } from "@/lib/utils";

const SPAN: Record<string, string> = {
  quarter: "col-span-3",
  third: "col-span-4",
  half: "col-span-6",
  full: "col-span-12",
};

export function LayoutSuggestionCard({
  suggestion,
  onApply,
  onDismiss,
  onUndo,
  busy = false,
  canUndo = false,
}: {
  suggestion: LayoutSuggestion;
  onApply: () => void;
  onDismiss: () => void;
  onUndo: () => void;
  busy?: boolean;
  canUndo?: boolean;
}) {
  return (
    <section className="rounded-card border border-border bg-card p-4 shadow-card">
      <h2 className="text-sm font-semibold text-foreground">
        AI layout suggestion
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        {suggestion.explanation}
      </p>
      <div
        aria-hidden="true"
        className="mt-3 grid grid-cols-12 gap-1 rounded-control bg-muted p-2"
      >
        {suggestion.items.map((item) => (
          <div
            key={item.item_id}
            className={cn(
              "h-6 rounded-sm border border-border bg-card",
              SPAN[item.width] ?? "col-span-6",
            )}
          />
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" onClick={onApply} disabled={busy}>
          {busy ? "Applying…" : "Apply suggestion"}
        </Button>
        <Button variant="secondary" size="sm" onClick={onDismiss} disabled={busy}>
          Dismiss
        </Button>
        {canUndo && (
          <Button variant="ghost" size="sm" onClick={onUndo} disabled={busy}>
            Undo
          </Button>
        )}
      </div>
    </section>
  );
}
