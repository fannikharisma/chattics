"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export function DatasetSearch({ initialSearch }: { initialSearch: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const currentSearch = params.get("search") ?? "";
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
      router.replace(
        next
          ? `${pathname}?search=${encodeURIComponent(next)}`
          : pathname,
        { scroll: false },
      );
    }, 250);

    return () => window.clearTimeout(timer);
  }, [search, currentSearch, pathname, router]);

  return (
    <div className="w-full sm:max-w-[420px]">
      <Label htmlFor="dataset-search">Search Datasets</Label>
      <Input
        id="dataset-search"
        type="search"
        placeholder="Name or Question"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
        className="mt-1.5"
      />
    </div>
  );
}
