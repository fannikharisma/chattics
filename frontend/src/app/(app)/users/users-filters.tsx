"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";

type RoleFilter = "all" | "tenant_admin" | "user";
type StatusFilter = "all" | "active" | "deactivated";

function normalizeRole(value: string | null): RoleFilter {
  return value === "tenant_admin" || value === "user" ? value : "all";
}

function normalizeStatus(value: string | null): StatusFilter {
  return value === "active" || value === "deactivated" ? value : "all";
}

function queryFor(
  search: string,
  role: RoleFilter,
  status: StatusFilter,
): string {
  const query = new URLSearchParams();
  if (search.trim()) query.set("search", search.trim());
  if (role !== "all") query.set("role", role);
  if (status !== "all") query.set("status", status);
  return query.toString();
}

export function UsersFilters({ initialSearch }: { initialSearch: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const currentSearch = params.get("search") ?? "";
  const currentRole = normalizeRole(params.get("role"));
  const currentStatus = normalizeStatus(params.get("status"));

  const [search, setSearch] = useState(initialSearch);
  const lastPushed = useRef(initialSearch);

  useEffect(() => {
    if (currentSearch !== lastPushed.current) {
      setSearch(currentSearch);
    }
  }, [currentSearch]);

  useEffect(() => {
    const next = search.trim();
    if (next === currentSearch) return;

    const timer = window.setTimeout(() => {
      lastPushed.current = next;
      const query = queryFor(search, currentRole, currentStatus);
      router.replace(
        query ? `${pathname}?${query}` : pathname,
        { scroll: false },
      );
    }, 250);

    return () => window.clearTimeout(timer);
  }, [search, currentSearch, currentRole, currentStatus, pathname, router]);

  function replaceFilters(role: RoleFilter, status: StatusFilter) {
    lastPushed.current = search.trim();
    const query = queryFor(search, role, status);
    router.replace(query ? `${pathname}?${query}` : pathname, {
      scroll: false,
    });
  }

  return (
    <div className="flex flex-wrap gap-3">
      <Input
        type="search"
        aria-label="Search by name or email"
        placeholder="Search by name or email"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
        className="min-w-[220px] flex-1"
      />
      <div className="w-full sm:w-[170px]">
        <NativeSelect
          aria-label="Filter by role"
          value={currentRole}
          onChange={(event) =>
            replaceFilters(normalizeRole(event.target.value), currentStatus)
          }
        >
          <option value="all">All roles</option>
          <option value="tenant_admin">Tenant Admin</option>
          <option value="user">User</option>
        </NativeSelect>
      </div>
      <div className="w-full sm:w-[170px]">
        <NativeSelect
          aria-label="Filter by status"
          value={currentStatus}
          onChange={(event) =>
            replaceFilters(currentRole, normalizeStatus(event.target.value))
          }
        >
          <option value="all">All</option>
          <option value="active">Active</option>
          <option value="deactivated">Deactivated</option>
        </NativeSelect>
      </div>
    </div>
  );
}