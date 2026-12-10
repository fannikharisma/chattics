"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

import { AskBox } from "@/components/app/ask-box";
import { EmptyState } from "@/components/app/empty-state";
import { MessageThread } from "@/components/app/message-thread";
import { ResultTable } from "@/components/app/result-table";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ApiError, apiFetch } from "@/lib/api";
import type {
  AskAnswer,
  ChatMessage,
  LiveTable,
  ShowData,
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
    columns: message.columns ?? [],
    rowCount: message.row_count ?? null,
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
      columns: [],
      rowCount: null,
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
      columns: answer.columns ?? [],
      rowCount: answer.row_count ?? null,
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
    columns: answer.columns ?? [],
    rowCount: answer.row_count ?? null,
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
  const [loaded, setLoaded] = useState<string[]>([]);
  const [busyTable, setBusyTable] = useState<string | null>(null);
  const [tableError, setTableError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failedQuestion, setFailedQuestion] = useState<string | null>(null);

  function questionFor(messageId: string): string {
    const index = messages.findIndex(
      (message) => message.messageId === messageId,
    );
    for (let at = index - 1; at >= 0; at -= 1) {
      const message = messages[at];
      if (message.role === "user" && message.text) return message.text;
    }
    return "Your table";
  }

  async function ask(question: string): Promise<boolean> {
    if (pending) return false;
    setPending(true);
    setError(null);
    setTableError(null);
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
          columns: [],
          rowCount: null,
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
        setLoaded((ids) =>
          ids.includes(answer.message_id)
            ? ids
            : [...ids, answer.message_id],
        );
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

  async function showData(messageId: string) {
    if (busyTable) return;
    setBusyTable(messageId);
    setTableError(null);
    try {
      const data = await apiFetch<ShowData>(
        `/messages/${messageId}/show-data`,
        { method: "POST" },
      );
      setTable({
        messageId,
        question: questionFor(messageId),
        columns: data.columns ?? [],
        rows: data.rows ?? [],
        rowCount: data.row_count ?? 0,
      });
      setLoaded((ids) =>
        ids.includes(messageId) ? ids : [...ids, messageId],
      );
    } catch (caught) {
      setTableError(
        caught instanceof ApiError
          ? caught.message
          : "The table could not be shown. Please try again.",
      );
    } finally {
      setBusyTable(null);
    }
  }

  async function saveDataset(messageId: string, name: string) {
    await apiFetch<{ id: string }>("/datasets", {
      method: "POST",
      body: JSON.stringify({ message_id: messageId, name }),
    });
    router.refresh();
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
          openMessageId={table?.messageId ?? null}
          loaded={loaded}
          busyMessageId={busyTable}
          onVerdict={(messageId, verdict) =>
            void recordVerdict(messageId, verdict)
          }
          onShowData={(messageId) => void showData(messageId)}
        />
        <AskBox pending={pending} error={error} onAsk={ask} onRetry={retry} />
      </div>

      <div className="flex min-w-0 flex-col gap-2">
        {tableError && (
          <p
            role="alert"
            className="rounded-control bg-danger-bg px-3 py-2 text-sm text-destructive"
          >
            {tableError}
          </p>
        )}
        {table ? (
          <>
            <div className="flex justify-end">
              <Button
                variant="secondary"
                disabled={busyTable !== null}
                onClick={() => void showData(table.messageId)}
              >
                Refresh
              </Button>
            </div>
            <ResultTable
              key={table.messageId}
              table={table}
              refreshing={busyTable === table.messageId}
              onSave={(name) => saveDataset(table.messageId, name)}
            />
          </>
        ) : busyTable ? (
          <Card>
            <p
              role="status"
              className="p-5 text-base text-muted-foreground"
            >
              Running live…
            </p>
          </Card>
        ) : (
          <Card>
            <EmptyState title="No table open">
              Ask a Question, or press Show data on an earlier answer.
            </EmptyState>
          </Card>
        )}
      </div>
    </div>
  );
}