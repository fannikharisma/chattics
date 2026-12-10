"use client";

import { useEffect, useRef, useState } from "react";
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

type ChartTheme = {
  color: string[];
  fontFamily: string;
  text: string;
  border: string;
  card: string;
  reducedMotion: boolean;
};

function readTheme(): ChartTheme {
  if (typeof window === "undefined") {
    return {
      color: [],
      fontFamily: "system-ui, sans-serif",
      text: "",
      border: "",
      card: "",
      reducedMotion: true,
    };
  }
  const styles = getComputedStyle(document.documentElement);
  const read = (name: string) => styles.getPropertyValue(name).trim();
  return {
    color: PALETTE_KEYS.map(read).filter(Boolean),
    fontFamily: read("--font-figtree") || "system-ui, sans-serif",
    text: read("--muted-foreground"),
    border: read("--border"),
    card: read("--card"),
    reducedMotion: window.matchMedia("(prefers-reduced-motion: reduce)")
      .matches,
  };
}

function themeOption(theme: ChartTheme): EChartsLibOption {
  return {
    color: theme.color,
    animation: !theme.reducedMotion,
    animationDuration: 200,
    textStyle: { fontFamily: theme.fontFamily, color: theme.text, fontSize: 12 },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    xAxis: {
      axisLine: { lineStyle: { color: theme.text } },
      axisTick: { show: false },
      axisLabel: { color: theme.text },
      splitLine: { show: false },
    },
    yAxis: {
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: theme.text },
      splitLine: { lineStyle: { color: theme.border } },
    },
    tooltip: {
      backgroundColor: theme.card,
      borderColor: theme.border,
      textStyle: { color: theme.text },
    },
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
  const base = themeOption(theme);
  const container = useRef<HTMLDivElement | null>(null);
  const chart = useRef<{ resize: () => void } | null>(null);

  useEffect(() => {
    const element = container.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      chart.current?.resize();
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={container} className="w-full">
      <ReactECharts
        onChartReady={(instance: { resize: () => void }) => {
          chart.current = instance;
        }}
        option={
          {
            ...base,
            ...option,
            xAxis: option.xAxis
              ? { ...(base.xAxis as object), ...option.xAxis }
              : base.xAxis,
            yAxis: option.yAxis
              ? { ...(base.yAxis as object), ...option.yAxis }
              : base.yAxis,
            tooltip: { ...(base.tooltip as object), ...option.tooltip },
          } as EChartsLibOption
        }
        notMerge
        lazyUpdate
        style={{ width: "100%", height }}
      />
    </div>
  );
}
