import Link from "next/link";

import { EmptyState } from "@/components/app/empty-state";
import { StatusChip } from "@/components/app/status-chip";
import { buttonClasses } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { serverFetch } from "@/lib/api.server";
import { roleLabel } from "@/lib/menus";
import type { TenantUser } from "@/lib/types";

import { UserRowActions } from "./user-row-actions";
import { UsersFilters } from "./users-filters";
import type { UsersSearchParams } from "./page";

const ROLES = new Set(["all", "tenant_admin", "user"]);
const STATUSES = new Set(["all", "active", "deactivated"]);

type RoleFilter = "all" | "tenant_admin" | "user";
type StatusFilter = "all" | "active" | "deactivated";

function first(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value[0] ?? "";
  return value ?? "";
}

function roleFilter(value: string): RoleFilter {
  return ROLES.has(value) ? (value as RoleFilter) : "all";
}

function statusFilter(value: string): StatusFilter {
  return STATUSES.has(value) ? (value as StatusFilter) : "all";
}

export async function UsersSection({
  searchParams,
}: {
  searchParams: UsersSearchParams;
}) {
  const params = await searchParams;
  const search = first(params.search).trim();
  const role = roleFilter(first(params.role));
  const status = statusFilter(first(params.status));

  const query = new URLSearchParams();
  query.set("role", role);
  query.set("status", status);
  if (search) query.set("search", search);

  const users = await serverFetch<TenantUser[]>(
    `/users?${query.toString()}`,
  );

  const filtered = Boolean(search) || role !== "all" || status !== "all";

  return (
    <>
      <UsersFilters initialSearch={search} />

      <div className="mt-3 overflow-hidden rounded-card border border-border bg-card">
        {users.length === 0 ? (
          <EmptyState
            action={
              filtered ? (
                <Link
                  href="/users"
                  className={buttonClasses({ variant: "secondary", size: "sm" })}
                >
                  Clear search
                </Link>
              ) : undefined
            }
          >
            {filtered
              ? "No User matches."
              : "No Users yet. Use Add a User to add the first one."}
          </EmptyState>
        ) : (
          <Table aria-label="Users">
            <TableHeader>
              <tr>
                <TableHead>Name</TableHead>
                <TableHead>Email</TableHead>
                <TableHead>Role</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </tr>
            </TableHeader>
            <TableBody>
              {users.map((user) => (
                <TableRow key={user.id}>
                  <TableCell className="font-medium">
                    {user.full_name}
                    {user.is_you && (
                      <span className="ml-1 font-normal text-muted-foreground">
                        (you)
                      </span>
                    )}
                  </TableCell>
                  <TableCell>{user.email}</TableCell>
                  <TableCell>{roleLabel(user.role)}</TableCell>
                  <TableCell>
                    <StatusChip
                      tone={user.status === "active" ? "success" : "danger"}
                    >
                      {user.status === "active" ? "Active" : "Deactivated"}
                    </StatusChip>
                  </TableCell>
                  <TableCell>
                    <UserRowActions user={user} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </>
  );
}