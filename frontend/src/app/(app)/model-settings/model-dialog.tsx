"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { ConnectionChecklist } from "@/components/app/connection-checklist";
import { Button, buttonClasses } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { ApiError, apiFetch } from "@/lib/api";
import type { ModelSettings, ModelTest } from "@/lib/types";

import { PROVIDERS } from "./model-options";

type Values = {
  provider: string;
  model_name: string;
  address: string;
  api_key: string;
};

const FIELD_NAMES = new Set<keyof Values>([
  "provider",
  "model_name",
  "address",
  "api_key",
]);

function defaults(settings: ModelSettings): Values {
  return {
    provider: settings.provider ?? "",
    model_name: settings.model_name ?? "",
    address: settings.address ?? "",
    api_key: "",
  };
}

function modelSchema(requiresKey: boolean) {
  return z
    .object({
      provider: z.string().trim().min(1, "Choose a provider."),
      model_name: z.string().trim().min(1, "Enter the model name."),
      address: z.string().trim(),
      api_key: z.string(),
    })
    .superRefine((values, ctx) => {
      if (!PROVIDERS.some((provider) => provider.value === values.provider)) {
        ctx.addIssue({
          code: "custom",
          path: ["provider"],
          message: "Choose a provider.",
        });
      }
      if (values.provider === "other" && !values.address) {
        ctx.addIssue({
          code: "custom",
          path: ["address"],
          message: "Enter the provider’s address.",
        });
      }
      if (requiresKey && !values.api_key.trim()) {
        ctx.addIssue({
          code: "custom",
          path: ["api_key"],
          message: "Paste the API key.",
        });
      }
    });
}

function duration(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

export function ModelDialog({
  autoTest,
  onOpenChange,
  settings,
  onSaved,
}: {
  autoTest: boolean;
  onOpenChange: (open: boolean) => void;
  settings: ModelSettings;
  onSaved: () => void;
}) {
  const router = useRouter();
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<ModelTest | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [replacing, setReplacing] = useState(false);

  const requiresKey = !settings.key_saved || replacing;
  const schema = useMemo(() => modelSchema(requiresKey), [requiresKey]);

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: defaults(settings),
  });

  const provider = useWatch({ control: form.control, name: "provider" });
  const canSave = result !== null && result.error === null && !testing;

  const onTest = useCallback(async (values: Values) => {
    setTesting(true);
    setFormError(null);
    setResult(null);
    try {
      const response = await apiFetch<ModelTest>("/model-settings/test", {
        method: "POST",
        body: JSON.stringify(values),
      });
      setResult(response);
    } catch (error) {
      setFormError(
        error instanceof ApiError
          ? error.message
          : "Something went wrong. Please try again.",
      );
    } finally {
      setTesting(false);
    }
  }, []);

  const onReplaceKey = useCallback(() => {
    setReplacing(true);
    form.setValue("api_key", "");
    setResult(null);
    setFormError(null);
  }, [form]);

  async function onSave(values: Values) {
    if (!canSave) return;

    setFormError(null);
    try {
      await apiFetch<ModelSettings>("/model-settings", {
        method: "PUT",
        body: JSON.stringify(values),
      });
      onSaved();
      onOpenChange(false);
      router.refresh();
    } catch (error) {
      if (!(error instanceof ApiError)) {
        setFormError("Something went wrong. Please try again.");
        return;
      }
      if (error.code === "test_required") setResult(null);
      for (const [field, message] of Object.entries(error.fields ?? {})) {
        if (FIELD_NAMES.has(field as keyof Values)) {
          form.setError(field as keyof Values, { message });
        }
      }
      setFormError(error.message);
    }
  }

  // "Test again" opens this dialog and runs the hello test once on mount.
  useEffect(() => {
    if (autoTest) void form.handleSubmit(onTest)();
  }, [autoTest, form, onTest]);

  // Editing any field invalidates the last passing test.
  useEffect(() => {
    const subscription = form.watch((_values, info) => {
      if (info.type === undefined) return;
      setResult(null);
      setFormError(null);
    });
    return () => subscription.unsubscribe();
  }, [form]);

  function fieldError(name: keyof Values): string | undefined {
    const message = form.formState.errors[name]?.message;
    return typeof message === "string" ? message : undefined;
  }

  const providerError = fieldError("provider");
  const modelError = fieldError("model_name");
  const addressError = fieldError("address");
  const keyError = fieldError("api_key");

  return (
    <Dialog open onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>AI model</DialogTitle>
          <DialogDescription>
            Test the model before saving. Only the word hello is sent.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={form.handleSubmit(onSave)} noValidate>
          <FormField
            id="provider"
            label="AI provider"
            error={providerError}
          >
            <NativeSelect
              id="provider"
              disabled={testing}
              aria-invalid={Boolean(providerError)}
              aria-describedby={providerError ? "provider-error" : undefined}
              {...form.register("provider")}
            >
              <option value="">Choose a provider…</option>
              {PROVIDERS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </NativeSelect>
          </FormField>

          <FormField
            id="model_name"
            label="Model name"
            help="The model name from your provider."
            error={modelError}
          >
            <Input
              id="model_name"
              autoComplete="off"
              spellCheck={false}
              placeholder="The model name from your provider"
              disabled={testing}
              aria-invalid={Boolean(modelError)}
              aria-describedby={modelError ? "model_name-error" : undefined}
              {...form.register("model_name")}
            />
          </FormField>

          {provider === "other" && (
            <FormField
              id="address"
              label="Address"
              help="The base URL of your OpenAI-compatible provider."
              error={addressError}
            >
              <Input
                id="address"
                autoComplete="off"
                spellCheck={false}
                placeholder="https://your-provider.example.com/v1"
                disabled={testing}
                aria-invalid={Boolean(addressError)}
                aria-describedby={addressError ? "address-error" : undefined}
                {...form.register("address")}
              />
            </FormField>
          )}

          {requiresKey ? (
            <FormField
              id="api_key"
              label="API key"
              help="Write-only. After saving, the key is encrypted and cannot be shown again."
              error={keyError}
            >
              <Input
                id="api_key"
                type="password"
                autoComplete="new-password"
                spellCheck={false}
                placeholder="Paste the key from your provider"
                disabled={testing}
                aria-invalid={Boolean(keyError)}
                aria-describedby={keyError ? "api_key-error" : undefined}
                {...form.register("api_key")}
              />
            </FormField>
          ) : (
            <div className="mt-3">
              <p className="text-sm font-medium text-foreground">API key</p>
              <div className="mt-1.5 flex min-h-11 flex-wrap items-center justify-between gap-2 rounded-control border border-input bg-card px-3 py-1.5">
                <span className="text-sm text-foreground">Saved and hidden</span>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={onReplaceKey}
                  disabled={testing}
                >
                  Replace key
                </Button>
              </div>
            </div>
          )}

          {formError && (
            <p role="alert" className="mt-3 text-sm text-destructive">
              {formError}
            </p>
          )}

          {testing && (
            <p role="status" className="mt-4 text-sm text-muted-foreground">
              Testing the model…
            </p>
          )}

          {!testing && result && (
            <div className="mt-4">
              <ConnectionChecklist
                items={result.checklist}
                error={result.error?.message ?? null}
                failureTitle="Model test failed"
              />
              {result.error === null && (
                <p className="mt-3 text-sm text-foreground">
                  {result.message}{" "}
                  <span className="text-muted-foreground">
                    Tested in {duration(result.duration_ms)}.
                  </span>
                </p>
              )}
            </div>
          )}

          <DialogFooter>
            <DialogClose className={buttonClasses({ variant: "secondary" })}>
              Cancel
            </DialogClose>
            <Button
              variant="secondary"
              onClick={form.handleSubmit(onTest)}
              disabled={testing || form.formState.isSubmitting}
            >
              {testing ? "Testing…" : "Test model"}
            </Button>
            <Button
              type="submit"
              disabled={!canSave || form.formState.isSubmitting}
            >
              {form.formState.isSubmitting ? "Saving…" : "Save AI model"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}