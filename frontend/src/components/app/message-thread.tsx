import { Button } from "@/components/ui/button";
import type { ThreadMessage } from "@/lib/types";

import { AssumptionCard } from "./assumption-card";
import { KpiNote } from "./kpi-note";

function TableAction({
  message,
  open,
  loaded,
  busy,
  onShowData,
}: {
  message: ThreadMessage;
  open: boolean;
  loaded: boolean;
  busy: boolean;
  onShowData: (messageId: string) => void;
}) {
  if (message.columns.length === 0 || open) return null;
  return (
    <Button
      variant="ghost"
      size="sm"
      className="self-start"
      disabled={busy || message.messageId === null}
      onClick={() => message.messageId && onShowData(message.messageId)}
    >
      {busy ? "Running live…" : loaded ? "Table shown" : "Show data"}
    </Button>
  );
}

export function MessageThread({
  messages,
  pending,
  openMessageId,
  loaded,
  busyMessageId,
  onVerdict,
  onShowData,
}: {
  messages: ThreadMessage[];
  pending: boolean;
  openMessageId: string | null;
  loaded: string[];
  busyMessageId: string | null;
  onVerdict: (messageId: string, verdict: "yes" | "no") => void;
  onShowData: (messageId: string) => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      {messages.map((message) => {
        if (message.role === "user") {
          return (
            <p
              key={message.key}
              className="w-fit max-w-full rounded-card bg-secondary px-4 py-2 text-base text-secondary-foreground"
            >
              {message.text}
            </p>
          );
        }
        if (message.kind === "clarification") {
          return (
            <div
              key={message.key}
              className="rounded-card border border-border bg-card px-4 py-3 text-base text-foreground"
            >
              {message.text}
            </div>
          );
        }
        return (
          <div key={message.key} className="flex flex-col gap-2">
            {message.kind === "kpi_note" ? (
              <KpiNote kpiName={message.kpiName} />
            ) : (
              <AssumptionCard message={message} onVerdict={onVerdict} />
            )}
            <TableAction
              message={message}
              open={
                message.messageId !== null &&
                message.messageId === openMessageId
              }
              loaded={
                message.messageId !== null &&
                loaded.includes(message.messageId)
              }
              busy={
                message.messageId !== null &&
                message.messageId === busyMessageId
              }
              onShowData={onShowData}
            />
          </div>
        );
      })}
      {pending && (
        <p role="status" className="text-sm text-muted-foreground">
          Thinking about your Question…
        </p>
      )}
    </div>
  );
}