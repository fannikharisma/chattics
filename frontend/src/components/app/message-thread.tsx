import type { ThreadMessage } from "@/lib/types";

import { AssumptionCard } from "./assumption-card";
import { KpiNote } from "./kpi-note";

export function MessageThread({
  messages,
  pending,
  onVerdict,
}: {
  messages: ThreadMessage[];
  pending: boolean;
  onVerdict: (messageId: string, verdict: "yes" | "no") => void;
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
        if (message.kind === "kpi_note") {
          return <KpiNote key={message.key} kpiName={message.kpiName} />;
        }
        return (
          <AssumptionCard
            key={message.key}
            message={message}
            onVerdict={onVerdict}
          />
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