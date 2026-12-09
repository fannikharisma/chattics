import { Suspense } from "react";
import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";
import { getContext } from "@/lib/session";

import { QueryLogSection } from "./query-log-section";

export type QueryLogSearchParams = Promise<{
  search?: string | string[];
  user?: string | string[];
  verdict?: string | string[];
  result?: string | string[];
  page?: string | string[];
  entry?: string | string[];
}>;

export default function QueryLogPage({
  searchParams,
}: {
  searchParams: QueryLogSearchParams;
}) {
  return (
    <div className="mx-auto w-full max-w-[1100px]">
      <Suspense fallback={<QueryLogFallback />}>
        <QueryLogAccess searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function QueryLogAccess({
  searchParams,
}: {
  searchParams: QueryLogSearchParams;
}) {
  const { context } = await getContext();

  if (context.identity.role === "user") {
    return (
      <>
        <PageHeader title="Query Log" />
        <div className="mx-auto w-full max-w-[680px] py-16">
          <h2 className="text-3xl font-semibold tracking-tight text-foreground">
            You do not have access to this page
          </h2>
          <p className="mt-2 text-base text-muted-foreground">
            The Query Log is read by a Tenant Admin.
          </p>
          <Link
            href="/conversations"
            className={buttonClasses({ variant: "secondary", className: "mt-5" })}
          >
            Back to Conversations
          </Link>
        </div>
      </>
    );
  }

  if (context.identity.role === "platform_admin" && !context.tenant) {
    return (
      <>
        <PageHeader title="Query Log" />
        <p className="rounded-card border border-border bg-card px-6 py-7 text-center text-muted-foreground shadow-card">
          Choose a Tenant to read its Query Log.
        </p>
      </>
    );
  }

  const tenantName = context.tenant?.name ?? "this Tenant";

  return (
    <>
      <PageHeader
        title="Query Log"
        description={`Every Question asked in ${tenantName}, with the Query the AI wrote and the User’s answer to each Assumption. Read-only. Entries are kept even when a Conversation is deleted.`}
      />
      <QueryLogSection searchParams={searchParams} />
    </>
  );
}

function QueryLogFallback() {
  return (
    <div aria-hidden="true" className="space-y-4">
      <div className="h-9 w-1/3 animate-pulse rounded-control bg-muted" />
      <div className="h-11 w-full animate-pulse rounded-control bg-muted" />
      <div className="h-64 rounded-card border border-border bg-card" />
    </div>
  );
}