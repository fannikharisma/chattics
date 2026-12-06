import { Suspense } from "react";
import { notFound } from "next/navigation";

import { ApiError } from "@/lib/api";
import { serverFetch } from "@/lib/api.server";
import type { ChatMessage } from "@/lib/types";

import { ConversationWorkspace } from "../conversation-workspace";

export default function ConversationPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <Suspense fallback={<ConversationFallback />}>
      <ConversationById params={params} />
    </Suspense>
  );
}

async function ConversationById({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const messages = await serverFetch<ChatMessage[]>(
    `/conversations/${id}`,
  ).catch((error) => {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  });

  return (
    <ConversationWorkspace
      conversationId={id}
      initialMessages={messages}
      greetingName={null}
    />
  );
}

function ConversationFallback() {
  return (
    <div aria-hidden="true">
      <div className="h-40 animate-pulse rounded-card border border-border bg-card" />
    </div>
  );
}