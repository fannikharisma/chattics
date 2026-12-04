"use client";

import { useState } from "react";
import Link from "next/link";

import { EmptyState } from "@/components/app/empty-state";
import { StatusChip } from "@/components/app/status-chip";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { ModelSettings } from "@/lib/types";

import { ModelDialog } from "./model-dialog";
import { providerLabel } from "./model-options";

export function ModelSettingsCard({ settings }: { settings: ModelSettings }) {
  const [open, setOpen] = useState(false);
  const [autoTest, setAutoTest] = useState(false);
  const [justSaved, setJustSaved] = useState(false);

  function openDialog(test: boolean) {
    setAutoTest(test);
    setJustSaved(false);
    setOpen(true);
  }

  function changeOpen(next: boolean) {
    setOpen(next);
    if (!next) setAutoTest(false);
  }

  const working = settings.status === "working";

  return (
    <>
      {justSaved && (
        <p
          role="status"
          className="mb-4 rounded-card border border-border bg-secondary px-4 py-3 text-sm text-secondary-foreground"
        >
          AI model saved. Next step: Semantic Layer.
        </p>
      )}

      <Card>
        {!working ? (
          <EmptyState
            title="No AI model yet"
            action={
              <Button onClick={() => openDialog(false)}>Set up AI model</Button>
            }
          >
            Choose the AI that writes the Queries for your Users’ Questions.
          </EmptyState>
        ) : (
          <div className="p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-xl font-semibold text-foreground">
                  {providerLabel(settings.provider)}
                </h2>
                <p className="mt-0.5 text-sm text-muted-foreground">
                  Tested and saved.
                </p>
              </div>
              <StatusChip tone="success">Working</StatusChip>
            </div>

            <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-[160px_1fr]">
              <dt className="text-muted-foreground">Model</dt>
              <dd className="break-words text-foreground">
                {settings.model_name ?? "—"}
              </dd>

              {settings.provider === "other" && (
                <>
                  <dt className="text-muted-foreground">Address</dt>
                  <dd className="break-words text-foreground">
                    {settings.address || "—"}
                  </dd>
                </>
              )}

              <dt className="text-muted-foreground">API key</dt>
              <dd className="text-foreground">Saved and hidden</dd>
            </dl>

            <div className="mt-5 flex flex-wrap gap-3">
              <Button variant="secondary" onClick={() => openDialog(false)}>
                Edit settings
              </Button>
              <Button variant="secondary" onClick={() => openDialog(true)}>
                Test again
              </Button>
            </div>

            <p className="mt-4 text-meta text-muted-foreground">
              Next step:{" "}
              <Link
                href="/semantic"
                className="text-primary underline underline-offset-2"
              >
                Semantic Layer
              </Link>
            </p>
          </div>
        )}
      </Card>

      {open && (
        <ModelDialog
          autoTest={autoTest}
          onOpenChange={changeOpen}
          settings={settings}
          onSaved={() => setJustSaved(true)}
        />
      )}
    </>
  );
}