import { Suspense } from "react";

import { getContext } from "@/lib/session";

import { ConversationWorkspace } from "./conversation-workspace";

export default function ConversationsPage() {
  return (
    <Suspense fallback={<LandingFallback />}>
      <Landing />
    </Suspense>
  );
}

async function Landing() {
  const { context } = await getContext();
  const firstName =
    context.identity.full_name.split(" ")[0] || context.identity.full_name;

  return (
    <ConversationWorkspace
      conversationId={null}
      initialMessages={[]}
      greetingName={firstName}
    />
  );
}

function LandingFallback() {
  return (
    <div aria-hidden="true" className="mx-auto w-full max-w-[680px] pt-6 md:pt-16">
      <div className="h-9 w-3/4 animate-pulse rounded-control bg-muted" />
    </div>
  );
}