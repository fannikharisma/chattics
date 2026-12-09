"use client";

import { useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";

import { Sheet, SheetContent } from "@/components/ui/sheet";

export function QueryLogDetailPanel({
  closeHref,
  children,
}: {
  closeHref: string;
  children: ReactNode;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(true);

  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) router.replace(closeHref, { scroll: false });
      }}
    >
      <SheetContent>{children}</SheetContent>
    </Sheet>
  );
}