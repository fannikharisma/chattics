"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import type { EChartsOption as EChartsLibOption } from "echarts";

import type { EChartsOption } from "@/lib/charts";

const ReactECharts = dynamic(() => import("echarts-for-react"), {
  ssr: false,
  loading: () => (
    <p role="status" className="py-10 text-center text-muted-foreground">
      Running live…
    </p>
  ),
});

const PALETTE_KEYS = [
  "--chart-1",
  "--chart-2",
  "--chart-3",
  "--chart-4",
  "--chart-5",
  "--chart-6",
];

function readTheme(): { fontFamily: string; color: string[] } {
  if (typeof window === "undefined") {
    return { fontFamily: "system-ui, sans-serif", color: [] };
  }
  const styles = getComputedStyle(document.documentElement);
  const read = (name: string) => styles.getPropertyValue(name).trim();
  return {
    fontFamily: read("--font-figtree") || "system-ui, sans-serif",
    color: PALETTE_KEYS.map(read).filter(Boolean),
  };
}

export function ChartCanvas({
  option,
  height = 260,
}: {
  option: EChartsOption;
  height?: number;
}) {
  const [theme] = useState(readTheme);

  return (
    <ReactECharts
      option={
        {
          ...option,
          color: theme.color.length > 0 ? theme.color : undefined,
          animationDuration: 200,
          textStyle: { fontFamily: theme.fontFamily },
          grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
        } as EChartsLibOption
      }
      notMerge
      lazyUpdate
      style={{ width: "100%", height }}
    />
  );
}
