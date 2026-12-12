/** Chart Configuration → ECharts option. Pure, dependency-free, tested. */

export type ChartType = "bar" | "line" | "pie" | "single_number";

export type ChartConfig = {
  type: ChartType;
  x?: string | null;
  y?: string | null;
  slices?: string | null;
  slice_size?: string | null;
  number_mode?: "first" | "total" | null;
};

/** The config for a newly chosen type; a single number starts at its first row. */
export function defaultChartConfig(type: ChartType): ChartConfig {
  return type === "single_number"
    ? { type, number_mode: "first" }
    : { type };
}

export type EChartsOption = {
  xAxis?: { type: "category"; data: string[] };
  yAxis?: { type: "value" };
  tooltip?: { trigger: "axis" | "item" };
  series?: Array<{
    type: "bar" | "line" | "pie";
    data: Array<number | null> | Array<{ name: string; value: number }>;
    radius?: string;
  }>;
};

const TYPE_LABELS: Record<ChartType, string> = {
  bar: "Bar",
  line: "Line",
  pie: "Pie",
  single_number: "Single number",
};

export function chartTypeLabel(type: string): string {
  return TYPE_LABELS[type as ChartType] ?? type;
}

function toNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const number = typeof value === "number" ? value : Number(value);
  return Number.isFinite(number) ? number : null;
}

function indexOf(columns: string[], name: string | null | undefined): number {
  return name == null ? -1 : columns.indexOf(name);
}

export function toEChartsOption(
  config: ChartConfig,
  columns: string[],
  rows: unknown[][],
): EChartsOption | null {
  if (config.type === "single_number") return null;

  if (config.type === "pie") {
    const nameIndex = indexOf(columns, config.slices);
    const valueIndex = indexOf(columns, config.slice_size);
    return {
      tooltip: { trigger: "item" },
      series: [
        {
          type: "pie",
          radius: "70%",
          data:
            nameIndex < 0 || valueIndex < 0
              ? []
              : rows.map((row) => ({
                  name: String(row[nameIndex] ?? ""),
                  value: toNumber(row[valueIndex]) ?? 0,
                })),
        },
      ],
    };
  }

  const xIndex = indexOf(columns, config.x);
  const yIndex = indexOf(columns, config.y);
  const categories =
    xIndex < 0 ? [] : rows.map((row) => String(row[xIndex] ?? ""));
  return {
    tooltip: { trigger: "axis" },
    xAxis: { type: "category", data: categories },
    yAxis: { type: "value" },
    series: [
      {
        type: config.type,
        data:
          yIndex < 0
            ? []
            : rows.map((row) => toNumber(row[yIndex])),
      },
    ],
  };
}

/** The value for a single-number Chart: first row or a sum, or null. */
export function singleNumberValue(
  config: ChartConfig,
  columns: string[],
  rows: unknown[][],
): number | null {
  if (rows.length === 0) return null;
  let index = indexOf(columns, config.y);
  if (index < 0) {
    for (let column = columns.length - 1; column >= 0; column -= 1) {
      if (rows.some((row) => toNumber(row[column]) !== null)) {
        index = column;
        break;
      }
    }
  }
  if (index < 0) return null;

  if (config.number_mode === "total") {
    let sum = 0;
    let counted = false;
    for (const row of rows) {
      const value = toNumber(row[index]);
      if (value !== null) {
        sum += value;
        counted = true;
      }
    }
    return counted ? sum : null;
  }
  return toNumber(rows[0][index]);
}
