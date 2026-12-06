import { Suspense, type ReactNode } from "react";

import { AppShell } from "@/components/app/app-shell";
import { serverFetch } from "@/lib/api.server";
import { requireSession } from "@/lib/session";
import type { ConversationSummary } from "@/lib/types";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<div className="min-h-dvh bg-background" />}>
      <AuthenticatedShell>{children}</AuthenticatedShell>
    </Suspense>
  );
}

async function AuthenticatedShell({ children }: { children: ReactNode }) {
  const { context, tenantDisabled } = await requireSession();
  const conversations = context.tenant
    ? await serverFetch<ConversationSummary[]>("/conversations")
    : [];

  return (
    <AppShell
      identity={context.identity}
      tenant={context.tenant}
      menus={context.menus}
      tenantDisabled={tenantDisabled}
      conversations={conversations}
    >
      {children}
    </AppShell>
  );
}