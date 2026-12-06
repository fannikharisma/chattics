"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

import { AskBox } from "@/components/app/ask-box";
import { EmptyState } from "@/components/app/empty-state";
import { MessageThread } from "@/components/app/message-thread";
import { ResultTable } from "@/components/app/result-table";
import { Card } from "@/components/ui/card";
import { ApiError, apiFetch } from "@/lib/api";
import type {
  AskAnswer,
  ChatMessage,
  LiveTable,
  ThreadMessage,
} from "@/lib/types";

const EXAMPLES = [
  "Which 5 vendors had the most late deliveries last quarter?",
  "What was our purchase order value by month?",
  "Show forecast accuracy by vendor for the last 6 months",
];

function toThread(message: ChatMessage): ThreadMessage {
  return {
    key: message.id,
    messageId: message.id,
    role: message.role,
    kind: message.kind,
    text: message.text ?? null,
    kpiName: message.kpi_name ?? null,
    verdict: message.verdict,
  };
}

function answerThread(answer: AskAnswer): ThreadMessage {
  if (answer.kind === "clarification") {
    return {
      key: answer.message_id,
      messageId: answer.message_id,
      role: "assistant",
      kind: "clarification",
      text: answer.clarification ?? null,
      kpiName: null,
      verdict: null,
    };
  }
  if (answer.kind === "kpi") {
    return {
      key: answer.message_id,
      messageId: answer.message_id,
      role: "assistant",
      kind: "kpi_note",
      text: null,
      kpiName: answer.kpi_name ?? null,
      verdict: "kpi_matched",
    };
  }
  return {
    key: answer.message_id,
    messageId: answer.message_id,
    role: "assistant",
    kind: "assumption",
    text: answer.assumption ?? null,
    kpiName: null,
    verdict: "no_answer",
  };
}

export function ConversationWorkspace({
  conversationId,
  initialMessages,
  greetingName,
}: {
  conversationId: string | null;
  initialMessages: ChatMessage[];
  greetingName: string | null;
}) {
  const router = useRouter();
  const [id, setId] = useState(conversationId);
  const [messages, setMessages] = useState<ThreadMessage[]>(() =>
    initialMessages.map(toThread),
  );
  const [table, setTable] = useState<LiveTable | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failedQuestion, setFailedQuestion] = useState<string | null>(null);

  async function ask(question: string): Promise<boolean> {
    if (pending) return false;
    setPending(true);
    setError(null);
    setFailedQuestion(null);
    try {
      let activeId = id;
      if (!activeId) {
        const created = await apiFetch<{ id: string }>("/conversations", {
          method: "POST",
        });
        activeId = created.id;
        setId(activeId);
      }
      const answer = await apiFetch<AskAnswer>(
        `/conversations/${activeId}/messages`,
        { method: "POST", body: JSON.stringify({ question }) },
      );
      setMessages((current) => [
        ...current,
        {
          key: `question-${answer.message_id}`,
          messageId: null,
          role: "user",
          kind: "question",
          text: question,
          kpiName: null,
          verdict: null,
        },
        answerThread(answer),
      ]);
      if (answer.kind !== "clarification") {
        setTable({
          messageId: answer.message_id,
          question,
          columns: answer.columns ?? [],
          rows: answer.rows ?? [],
          rowCount: answer.row_count,
        });
      }
      router.refresh();
      return true;
    } catch (caught) {
      setFailedQuestion(question);
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Something went wrong. Please try again.",
      );
      return false;
    } finally {
      setPending(false);
    }
  }

  async function recordVerdict(messageId: string, verdict: "yes" | "no") {
    setError(null);
    try {
      const result = await apiFetch<{ verdict: "confirmed" | "rejected" }>(
        `/messages/${messageId}/assumption-verdict`,
        { method: "POST", body: JSON.stringify({ verdict }) },
      );
      setMessages((current) =>
        current.map((message) =>
          message.messageId === messageId
            ? { ...message, verdict: result.verdict }
            : message,
        ),
      );
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Something went wrong. Please try again.",
      );
    }
  }

  const started = messages.length > 0 || pending || table !== null;
  const retry = failedQuestion ? () => void ask(failedQuestion) : undefined;

  if (!started) {
    return (
      <div className="mx-auto w-full max-w-[680px] pt-6 md:pt-16">
        <h1 className="text-3xl font-semibold tracking-tight text-foreground">
          {greetingName
            ? `Hi ${greetingName}, what do you want to know?`
            : "What do you want to know?"}
        </h1>
        <p className="mt-2 text-base text-muted-foreground">
          Ask in plain words. You get a live table.
        </p>

        <div className="mt-8">
          <AskBox
            pending={pending}
            error={error}
            onAsk={ask}
            onRetry={retry}
          />
        </div>

        <div className="mt-6">
          <p className="text-xs font-medium text-muted-foreground">
            Try asking
          </p>
          <div className="mt-2 flex flex-col gap-2">
            {EXAMPLES.map((question) => (
              <button
                key={question}
                type="button"
                disabled={pending}
                onClick={() => void ask(question)}
                className="min-h-11 rounded-control border border-border bg-card px-3 py-2 text-left text-sm text-foreground transition-colors duration-150 hover:bg-muted disabled:opacity-60"
              >
                {question}
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  const title =
    messages.find((message) => message.role === "user")?.text ?? "Conversation";

  return (
    <div className="mx-auto grid w-full max-w-[1280px] items-start gap-4 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-3">
        <h1 className="sr-only">{title}</h1>
        <MessageThread
          messages={messages}
          pending={pending}
          onVerdict={(messageId, verdict) => void recordVerdict(messageId, verdict)}
        />
        <AskBox pending={pending} error={error} onAsk={ask} onRetry={retry} />
      </div>

      <div className="min-w-0">
        {table ? (
          <ResultTable key={table.messageId} table={table} />
        ) : (
          <Card>
            <EmptyState title="No table open">
              Ask a Question to see its table here.
            </EmptyState>
          </Card>
        )}
      </div>
    </div>
  );
}