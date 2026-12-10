const MONTH_YEAR = new Intl.DateTimeFormat("en-GB", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const DAY_MONTH_YEAR = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

export function monthYear(iso: string): string {
  return MONTH_YEAR.format(new Date(iso));
}

export function savedDate(iso: string): string {
  return DAY_MONTH_YEAR.format(new Date(iso));
}

export function datasetUsedLabel(used: number): string {
  if (used === 0) return "Not used yet";
  return `Used in ${used} ${used === 1 ? "Chart" : "Charts"}`;
}

const NUMBER = new Intl.NumberFormat("en-GB", {
  maximumFractionDigits: 2,
});

export function formatNumber(value: number): string {
  return NUMBER.format(value);
}

export function periodLabel(days: number): string {
  if (days === 365) return "Last 12 months";
  if (days % 365 === 0) {
    const years = days / 365;
    return `Last ${years} ${years === 1 ? "year" : "years"}`;
  }
  if (days % 30 === 0) {
    const months = days / 30;
    return `Last ${months} ${months === 1 ? "month" : "months"}`;
  }
  return `Last ${days} ${days === 1 ? "day" : "days"}`;
}
