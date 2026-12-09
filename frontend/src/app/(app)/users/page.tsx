import { Suspense } from "react";
import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";
import { getContext } from "@/lib/session";

import { NewUserButton } from "./new-user-button";
import { UsersSection } from "./users-section";

export type UsersSearchParams = Promise<{
  search?: string | string[];
  role?: string | string[];
  status?: string | string[];
}>;

export default function UsersPage({
  searchParams,
}: {
  searchParams: UsersSearchParams;
}) {
  return (
    <div className="mx-auto w-full max-w-[1000px]">
      <Suspense fallback={<UsersFallback />}>
        <UsersAccess searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function UsersAccess({
  searchParams,
}: {
  searchParams: UsersSearchParams;
}) {
  const { context } = await getContext();

  if (context.identity.role === "user") {
    return (
      <>
        <PageHeader title="Users" />
        <div className="mx-auto w-full max-w-[680px] py-16">
          <h2 className="text-3xl font-semibold tracking-tight text-foreground">
            You do not have access to this page
          </h2>
          <p className="mt-2 text-base text-muted-foreground">
            Users are managed by a Tenant Admin.
          </p>
          <Link
            href="/conversations"
            className={buttonClasses({
              variant: "secondary",
              className: "mt-5",
            })}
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
        <PageHeader title="Users" />
        <p className="rounded-card border border-border bg-card px-6 py-7 text-center text-muted-foreground shadow-card">
          Choose a Tenant to manage its Users.
        </p>
      </>
    );
  }

  const tenantName = context.tenant?.name ?? "this Tenant";

  return (
    <>
      <PageHeader
        title="Users"
        description={`People in ${tenantName} who can sign in.`}
        actions={<NewUserButton />}
      />
      <UsersSection searchParams={searchParams} />
    </>
  );
}

function UsersFallback() {
  return (
    <div aria-hidden="true" className="space-y-4">
      <div className="h-9 w-1/3 animate-pulse rounded-control bg-muted" />
      <div className="h-11 w-full animate-pulse rounded-control bg-muted" />
      <div className="h-64 rounded-card border border-border bg-card" />
    </div>
  );
}