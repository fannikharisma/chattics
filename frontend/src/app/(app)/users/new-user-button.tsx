"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button, buttonClasses } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { FormField } from "@/components/ui/form-field";
import { Input } from "@/components/ui/input";
import { ApiError, apiFetch } from "@/lib/api";
import { roleLabel } from "@/lib/menus";
import type { TenantUserCreated } from "@/lib/types";
import { cn } from "@/lib/utils";

import { ROLE_DESCRIPTIONS, ROLES } from "./user-options";

const EMAIL_MESSAGE = "Enter an email, like name@company.com.";

const schema = z.object({
  full_name: z.string().trim().min(1, "Enter the User's full name."),
  email: z
    .string()
    .trim()
    .min(1, EMAIL_MESSAGE)
    .regex(/^[^@\s]+@[^@\s]+$/, EMAIL_MESSAGE),
  role: z.enum(["user", "tenant_admin"]),
});

type Values = z.infer<typeof schema>;

export function NewUserButton() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [added, setAdded] = useState<TenantUserCreated | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", email: "", role: "user" },
  });

  function changeOpen(next: boolean) {
    setOpen(next);
    if (!next) {
      form.reset();
      setAdded(null);
      setFormError(null);
    }
  }

  async function onSubmit(values: Values) {
    setFormError(null);
    try {
      const user = await apiFetch<TenantUserCreated>("/users", {
        method: "POST",
        body: JSON.stringify(values),
      });
      setAdded(user);
      router.refresh();
    } catch (error) {
      if (error instanceof ApiError) {
        let focus: keyof Values | null = null;
        for (const [field, message] of Object.entries(error.fields ?? {})) {
          if (field === "full_name" || field === "email" || field === "role") {
            form.setError(field, { message });
            focus ??= field;
          }
        }
        if (focus) form.setFocus(focus);
        else setFormError(error.message);
      } else {
        setFormError("Something went wrong. Please try again.");
      }
    }
  }

  const nameError = form.formState.errors.full_name?.message;
  const emailError = form.formState.errors.email?.message;
  const role = form.watch("role");

  return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger className={buttonClasses()}>Add a User</DialogTrigger>
      <DialogContent>
        {added ? (
          <>
            <DialogHeader>
              <DialogTitle>User added</DialogTitle>
            </DialogHeader>
            <p role="status" className="mt-3 text-sm text-foreground">
              Added <strong>{added.full_name}</strong>.
            </p>
            <p className="mt-2 text-sm text-muted-foreground">
              {added.sign_in_reminder}
            </p>
            <p className="mt-1 text-sm text-foreground">
              Email: <strong>{added.email}</strong>
            </p>
            <DialogFooter>
              <DialogClose className={buttonClasses()}>Done</DialogClose>
            </DialogFooter>
          </>
        ) : (
          <>
            <DialogHeader>
              <DialogTitle>Add a User</DialogTitle>
              <DialogDescription>
                In test mode there is no password.
              </DialogDescription>
            </DialogHeader>

            <form onSubmit={form.handleSubmit(onSubmit)} noValidate>
              <FormField
                id="new-user-name"
                label="Full name"
                error={nameError}
              >
                <Input
                  id="new-user-name"
                  autoComplete="off"
                  aria-invalid={Boolean(nameError)}
                  aria-describedby={
                    nameError ? "new-user-name-error" : undefined
                  }
                  {...form.register("full_name")}
                />
              </FormField>

              <FormField
                id="new-user-email"
                label="Email"
                error={emailError}
                help="Unique in this Tenant."
              >
                <Input
                  id="new-user-email"
                  type="email"
                  autoComplete="off"
                  aria-invalid={Boolean(emailError)}
                  aria-describedby={
                    emailError ? "new-user-email-error" : undefined
                  }
                  {...form.register("email")}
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
                      )}
                    >
                      <input
                        type="radio"
                        value={value}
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

              {formError && (
                <p role="alert" className="mt-3 text-sm text-destructive">
                  {formError}
                </p>
              )}

              <DialogFooter>
                <DialogClose
                  className={buttonClasses({ variant: "secondary" })}
                >
                  Cancel
                </DialogClose>
                <Button
                  type="submit"
                  disabled={form.formState.isSubmitting}
                >
                  {form.formState.isSubmitting ? "Adding…" : "Add User"}
                </Button>
              </DialogFooter>
            </form>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}