import { Button } from "@/components/ui/button";
import type { ThreadMessage } from "@/lib/types";

export function AssumptionCard({
  message,
  onVerdict,
}: {
  message: ThreadMessage;
  onVerdict: (messageId: string, verdict: "yes" | "no") => void;
}) {
  const answered =
    message.verdict === "confirmed" || message.verdict === "rejected";

  return (
    <div className="rounded-card border border-border bg-card p-4 shadow-card">
      <p className="text-base text-foreground">
        <span className="font-semibold">My assumption.</span> {message.text}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        {answered ? (
          <p>
            {message.verdict === "confirmed"
              ? "Thanks, your answer is saved."
              : "Noted. Say what to change in a follow-up."}
          </p>
        ) : (
          <>
            <span>Is this what you wanted?</span>
            <Button
              variant="secondary"
              onClick={() =>
                message.messageId && onVerdict(message.messageId, "yes")
              }
            >
              Yes
            </Button>
            <Button
              variant="secondary"
              onClick={() =>
                message.messageId && onVerdict(message.messageId, "no")
              }
            >
              No
            </Button>
          </>
        )}
      </div>
    </div>
  );
}