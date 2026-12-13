import { Suspense } from "react";
import Link from "next/link";

import { PageHeader } from "@/components/app/page-header";
import { buttonClasses } from "@/components/ui/button";
import { serverFetch } from "@/lib/api.server";
import { getContext } from "@/lib/session";
import type { ModelSettings } from "@/lib/types";

import { ModelSettingsCard } from "./model-settings-card";

export default function ModelSettingsPage() {
  return (
    <div className="mx-auto w-full max-w-[760px]">
      <Suspense fallback={<ModelSettingsFallback />}>
        <ModelSettingsAccess />
      </Suspense>
    </div>
  );
}

async function ModelSettingsAccess() {
  const { context } = await getContext();

  if (context.identity.role === "user") {
    return (
      <div className="mx-auto w-full max-w-[680px] py-16">
        <PageHeader
          title="Model settings"
          description="You do not have access to this page"
        />
        <p className="text-base text-muted-foreground">
          The AI model is managed by a Tenant Admin.
        </p>
        <Link
          href="/conversations"
          className={buttonClasses({ variant: "secondary", className: "mt-5" })}
        >
          Back to Conversations
        </Link>
      </div>
    );
  }

  if (context.identity.role === "platform_admin" && !context.tenant) {
    return (
      <>
        <PageHeader
          title="Model settings"
          description="The AI that writes Queries for this Tenant."
        />
        <p className="rounded-card border border-border bg-card px-6 py-7 text-center text-muted-foreground shadow-card">
          Choose a Tenant to set its AI model.
        </p>
      </>
    );
  }

  const settings = await serverFetch<ModelSettings>("/model-settings");
  return (
    <>
      <PageHeader
        title="Model settings"
        description="The AI that writes Queries for this Tenant."
      />
      <ModelSettingsCard settings={settings} />
    </>
  );
}

function ModelSettingsFallback() {
  return (
    <div aria-hidden="true">
      <div className="h-48 animate-pulse rounded-card border border-border bg-card" />
    </div>
  );
}