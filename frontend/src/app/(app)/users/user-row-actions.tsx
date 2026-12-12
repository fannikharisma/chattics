"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { StatusChip } from "@/components/app/status-chip";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetBody,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  ApiError,
  FALLBACK_MESSAGE,
  apiFetch,
  errorMessage,
} from "@/lib/api";
import { roleLabel } from "@/lib/menus";
import type { TenantUser } from "@/lib/types";
import { cn } from "@/lib/utils";

import {
  ROLE_DESCRIPTIONS,
  ROLES,
  STATUS_DESCRIPTIONS,
  STATUSES,
} from "./user-options";

const schema = z.object({
  full_name: z.string().trim().min(1, "Enter the User's full name."),
  role: z.enum(["user", "tenant_admin"]),
  status: z.enum(["active", "deactivated"]),
});

type Values = z.infer<typeof schema>;

function defaults(user: TenantUser): Values {
  return {
    full_name: user.full_name,
    role: user.role,
    status: user.status,
  };
}

export function UserRowActions({ user }: { user: TenantUser }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState<Values | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: defaults(user),
  });

  const self = user.is_you;
  const role = form.watch("role");
  const status = form.watch("status");
  const nameError = form.formState.errors.full_name?.message;

  function openDetails() {
    form.reset(defaults(user));
    setEditing(false);
    setNotice(null);
    setFormError(null);
    setOpen(true);
  }

  function startEdit() {
    form.reset(defaults(user));
    setEditing(true);
    setNotice(null);
    setFormError(null);
  }

  async function save(values: Values): Promise<boolean> {
    setSaving(true);
    setFormError(null);
    try {
      await apiFetch<TenantUser>(`/users/${user.id}`, {
        method: "PATCH",
        body: JSON.stringify(values),
      });
      router.refresh();
      return true;
    } catch (error) {
      if (error instanceof ApiError) {
        let focus: keyof Values | null = null;
        for (const [field, message] of Object.entries(error.fields ?? {})) {
          if (field === "full_name" || field === "role" || field === "status") {
            form.setError(field, { message });
            focus ??= field;
          }
        }
        if (focus) form.setFocus(focus);
        else setFormError(error.message);
      } else {
        setFormError(FALLBACK_MESSAGE);
      }
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function onSubmit(values: Values) {
    if (values.status === "deactivated" && user.status !== "deactivated") {
      setPending(values);
      setOpen(false);
      setConfirming(true);
      return;
    }

    const ok = await save(values);
    if (ok) {
      setEditing(false);
      setNotice(`Saved changes to ${values.full_name}.`);
    }
  }

  async function confirmDeactivate() {
    if (!pending) return;
    const ok = await save(pending);
    setConfirming(false);
    setPending(null);
    if (!ok) {
      setEditing(true);
      setOpen(true);
    }
  }

  async function reactivate() {
    setSaving(true);
    setFormError(null);
    try {
      await apiFetch<TenantUser>(`/users/${user.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: "active" }),
      });
      router.refresh();
      setNotice(`Reactivated ${user.full_name}.`);
    } catch (error) {
      setFormError(
        errorMessage(
          error,
          "That User could not be reactivated. Please try again.",
        ),
      );
    } finally {
      setSaving(false);
    }
  }

  function askDeactivate() {
    setPending({
      full_name: user.full_name,
      role: user.role,
      status: "deactivated",
    });
    setOpen(false);
    setConfirming(true);
  }

  return (
    <>
      <div className="flex justify-end">
        <Button variant="secondary" onClick={openDetails}>
          Details
        </Button>
      </div>

      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent>
          <SheetHeader>
            <div className="flex flex-wrap items-center gap-2">
              <SheetTitle>
                {editing ? `Edit ${user.full_name}` : user.full_name}
              </SheetTitle>
              <StatusChip
                tone={user.status === "active" ? "success" : "danger"}
              >
                {user.status === "active" ? "Active" : "Deactivated"}
              </StatusChip>
            </div>
            <SheetDescription>
              {user.email}
              {self ? " · This is you" : ""}
            </SheetDescription>
          </SheetHeader>

          <SheetBody>
            {editing ? (
              <form
                id={`edit-user-${user.id}`}
                onSubmit={form.handleSubmit(onSubmit)}
                noValidate
              >
                <FormField
                  id={`edit-user-name-${user.id}`}
                  label="Full name"
                  error={nameError}
                >
                  <Input
                    id={`edit-user-name-${user.id}`}
                    autoComplete="off"
                    aria-invalid={Boolean(nameError)}
                    aria-describedby={
                      nameError ? `edit-user-name-${user.id}-error` : undefined
                    }
                    {...form.register("full_name")}
                  />
                </FormField>

                <fieldset className="mt-4">
                  <legend className="text-sm font-medium text-foreground">
                    Role
                  </legend>
                  <div className="mt-2 space-y-2">
                    {ROLES.map((value) => (
                      <label
                        key={value}
                        className={cn(
                          "flex cursor-pointer items-start gap-3 rounded-card border border-border px-3 py-3",
                          role === value && "border-primary bg-secondary",
                          self && "cursor-not-allowed opacity-60",
                        )}
                      >
                        <input
                          type="radio"
                          value={value}
                          disabled={self}
                          className="mt-0.5 h-5 w-5 accent-primary"
                          {...form.register("role")}
                        />
                        <span className="text-sm">
                          <span className="block font-medium text-foreground">
                            {roleLabel(value)}
                          </span>
                          <span className="block text-meta text-muted-foreground">
                            {ROLE_DESCRIPTIONS[value]}
                          </span>
                        </span>
                      </label>
                    ))}
                  </div>
                </fieldset>

                <fieldset className="mt-4">
                  <legend className="text-sm font-medium text-foreground">
                    Status
                  </legend>
                  <div className="mt-2 space-y-2">
                    {STATUSES.map((value) => (
                      <label
                        key={value}
                        className={cn(
                          "flex cursor-pointer items-start gap-3 rounded-card border border-border px-3 py-3",
                          status === value && "border-primary bg-secondary",
                          self && "cursor-not-allowed opacity-60",
                        )}
                      >
                        <input
                          type="radio"
                          value={value}
                          disabled={self}
                          className="mt-0.5 h-5 w-5 accent-primary"
                          {...form.register("status")}
                        />
                        <span className="text-sm">
                          <span className="block font-medium text-foreground">
                            {value === "active" ? "Active" : "Deactivated"}
                          </span>
                          <span className="block text-meta text-muted-foreground">
                            {STATUS_DESCRIPTIONS[value]}
                          </span>
                        </span>
                      </label>
                    ))}
                  </div>
                </fieldset>

                {self && (
                  <p className="mt-3 text-meta text-muted-foreground">
                    This is you. You can’t change your own role or status.
                  </p>
                )}

                {formError && (
                  <p role="alert" className="mt-3 text-sm text-destructive">
                    {formError}
                  </p>
                )}
              </form>
            ) : (
              <>
                {notice && (
                  <p
                    role="status"
                    className="mb-4 rounded-control bg-secondary px-3 py-2 text-sm text-secondary-foreground"
                  >
                    {notice}
                  </p>
                )}
                {formError && (
                  <p role="alert" className="mb-4 text-sm text-destructive">
                    {formError}
                  </p>
                )}

                <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-3 text-sm max-sm:grid-cols-1">
                  <dt className="text-muted-foreground">Email</dt>
                  <dd className="break-words">{user.email}</dd>
                  <dt className="text-muted-foreground">Role</dt>
                  <dd>{roleLabel(user.role)}</dd>
                  <dt className="text-muted-foreground">Status</dt>
                  <dd>
                    {user.status === "active"
                      ? "Can sign in."
                      : "Can’t sign in. Their data is kept."}
                  </dd>
                </dl>

                {self && (
                  <p className="mt-4 text-meta text-muted-foreground">
                    This is you. You can’t change your own role or status.
                  </p>
                )}
              </>
            )}
          </SheetBody>

          <SheetFooter>
            {editing ? (
              <>
                <Button
                  key="save"
                  type="submit"
                  form={`edit-user-${user.id}`}
                  disabled={saving}
                >
                  Save changes
                </Button>
                <Button
                  key="cancel"
                  variant="secondary"
                  onClick={() => {
                    setEditing(false);
                    setFormError(null);
                  }}
                  disabled={saving}
                >
                  Cancel
                </Button>
              </>
            ) : (
              <>
                <Button variant="secondary" onClick={startEdit}>
                  Edit details
                </Button>
                {!self && user.status === "active" && (
                  <Button
                    variant="secondary"
                    onClick={askDeactivate}
                    disabled={saving}
                  >
                    Deactivate
                  </Button>
                )}
                {!self && user.status === "deactivated" && (
                  <Button
                    variant="secondary"
                    onClick={() => void reactivate()}
                    disabled={saving}
                  >
                    {saving ? "Reactivating…" : "Reactivate"}
                  </Button>
                )}
              </>
            )}
          </SheetFooter>
        </SheetContent>
      </Sheet>

      <AlertDialog
        open={confirming}
        onOpenChange={(next) => {
          setConfirming(next);
          if (!next) setPending(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogTitle>Deactivate {user.full_name}?</AlertDialogTitle>
          <AlertDialogDescription>
            This User will not be able to sign in. Their Conversations,
            Datasets, Charts and Dashboards are kept.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => void confirmDeactivate()}
              disabled={saving}
            >
              Deactivate User
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}