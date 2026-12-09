"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";

export function CopyQueryButton({ targetId }: { targetId: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    const text = document.getElementById(targetId)?.textContent;
    if (!text || !navigator.clipboard) return;

    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="mt-3 flex items-center gap-3">
      <Button variant="secondary" size="sm" onClick={() => void copy()}>
        {copied ? "Copied" : "Copy Query"}
      </Button>
      <span role="status" className="text-meta text-success">
        {copied ? "Query copied." : ""}
      </span>
    </div>
  );
}