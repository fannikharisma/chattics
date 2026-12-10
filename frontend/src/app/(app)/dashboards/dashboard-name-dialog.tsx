"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { ApiError, apiFetch } from "@/lib/api";
import type { DashboardSummary } from "@/lib/types";

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name for this Dashboard."),
});

type Values = z.infer<typeof schema>;

export function DashboardNameDialog({
  mode,
  dashboard,
  open,
  onOpenChange,
  onCreated,
}: {
  mode: "create" | "rename";
  dashboard?: { id: string; name: string };
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated?: (dashboard: DashboardSummary) => void;
}) {
  const router = useRouter();
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: dashboard?.name ?? "" },
  });

  function changeOpen(next: boolean) {
    if (next) {
      form.reset({ name: dashboard?.name ?? "" });
      setFormError(null);
    }
    onOpenChange(next);
  }

  async function onSubmit(values: Values) {
    setFormError(null);
    try {
      if (mode === "create") {
        const created = await apiFetch<DashboardSummary>("/dashboards", {
          method: "POST",
          body: JSON.stringify(values),
        });
        changeOpen(false);
        onCreated?.(created);
      } else if (dashboard) {
        await apiFetch<DashboardSummary>(`/dashboards/${dashboard.id}`, {
          method: "PATCH",
          body: JSON.stringify(values),
        });
        changeOpen(false);
        router.refresh();
      }
    } catch (caught) {
      if (caught instanceof ApiError) {
        if (caught.fields?.name) {
          form.setError("name", { message: caught.fields.name });
          form.setFocus("name");
        } else {
          setFormError(caught.message);
        }
      } else {
        setFormError("This Dashboard could not be saved. Please try again.");
      }
    }
  }

  const nameError = form.formState.errors.name?.message;
  const title = mode === "create" ? "New Dashboard" : "Rename Dashboard";

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {mode === "create"
              ? "Dashboards are private. Only you can see them."
              : "The Charts on this Dashboard are not affected."}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
          <FormField
            id="dashboard-name"
            label="Dashboard name"
            error={nameError}
            help="Unique among your Dashboards."
          >
            <Input
              id="dashboard-name"
              autoComplete="off"
              aria-invalid={Boolean(nameError)}
              aria-describedby={nameError ? "dashboard-name-error" : undefined}
              {...form.register("name")}
            />
          </FormField>
          {formError && (
            <p role="alert" className="mt-3 text-sm text-destructive">
              {formError}
            </p>
          )}
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              onClick={() => changeOpen(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={form.formState.isSubmitting}>
              {form.formState.isSubmitting
                ? "Saving…"
                : mode === "create"
                  ? "Create Dashboard"
                  : "Save name"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
