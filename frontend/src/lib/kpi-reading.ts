export const GRAINS = ["day", "week", "month", "quarter", "year"] as const;

export const GRAIN_LABELS: Record<string, string> = {
  day: "Day",
  week: "Week",
  month: "Month",
  quarter: "Quarter",
  year: "Year",
};

export const PERIOD_CHOICES = [
  { label: "Last day", days: 1 },
  { label: "Last week", days: 7 },
  { label: "Last month", days: 30 },
  { label: "Last year", days: 365 },
] as const;

const GRAIN_DEFAULT_DAYS: Record<string, number> = {
  day: 90,
  week: 91,
  month: 365,
  quarter: 365,
  year: 1825,
};

// v1 creates every Tenant at 730 and has no screen to change it.
const MAXIMUM_PERIOD_DAYS = 730;

const NO_ROWS = "The AI sees this text and never rows of data.";

export type KpiDraft = {
  name: string;
  also_called: string;
  description: string;
  grain: string;
  time_column: string;
  formula: string;
  default_period_days: string;
  unit: string;
  inputs: { source: string; label: string }[];
  rules: { text: string }[];
};

export function kpiReading(
  draft: KpiDraft,
  sourceName: (source: string) => string,
): string {
  const own = Number(draft.default_period_days);
  const fallback = GRAIN_DEFAULT_DAYS[draft.grain] ?? 365;
  const days = Math.min(own > 0 ? own : fallback, MAXIMUM_PERIOD_DAYS);

  const lines = [`Name: ${draft.name.trim()}`];
  if (draft.also_called.trim()) {
    lines.push(`Also called: ${draft.also_called.trim()}`);
  }
  if (draft.description.trim()) {
    lines.push(`What it means: ${draft.description.trim()}`);
  }
  lines.push(`Compare at: ${GRAIN_LABELS[draft.grain] ?? draft.grain}`);
  lines.push(`Time column: ${draft.time_column.trim()}`);
  lines.push(`Formula: ${draft.formula.trim()}`);
  if (draft.unit.trim()) {
    lines.push(`Unit: ${draft.unit.trim()}`);
  }
  lines.push(`Default period: ${days} days`);
  for (const input of draft.inputs) {
    lines.push(`Input: ${input.label.trim()} ← ${sourceName(input.source)}`);
  }
  for (const rule of draft.rules) {
    if (rule.text.trim()) lines.push(`Rule: ${rule.text.trim()}`);
  }
  lines.push(NO_ROWS);
  return lines.join("\n");
}