"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";

export function AskBox({
  pending,
  error,
  onAsk,
  onRetry,
}: {
  pending: boolean;
  error: string | null;
  onAsk: (question: string) => Promise<boolean>;
  onRetry?: () => void;
}) {
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const disabled = pending || busy;

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || disabled) return;
    setBusy(true);
    try {
      if (await onAsk(question)) setDraft("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="rounded-card border border-border bg-card p-4 shadow-card"
    >
      <Label htmlFor="ask-question">Your question</Label>
      <textarea
        id="ask-question"
        rows={2}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        disabled={disabled}
        placeholder="Ask a question about your data"
        className="mt-1 w-full resize-none rounded-control border border-input bg-card p-3 text-base text-foreground placeholder:text-muted-foreground disabled:opacity-60"
      />
      <div className="mt-3 flex justify-end">
        <Button type="submit" disabled={disabled || draft.trim() === ""}>
          Ask
        </Button>
      </div>
      {error && (
        <div
          role="alert"
          className="mt-3 rounded-control border border-border bg-danger-bg px-3 py-2 text-sm text-destructive"
        >
          <p>{error}</p>
          {onRetry && (
            <Button variant="secondary" size="sm" className="mt-2" onClick={onRetry}>
              Retry
            </Button>
          )}
        </div>
      )}
    </form>
  );
}