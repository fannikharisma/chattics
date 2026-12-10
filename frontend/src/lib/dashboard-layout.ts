export const DASHBOARD_WIDTHS = ["quarter", "third", "half", "full"] as const;

export type DashboardWidth = (typeof DASHBOARD_WIDTHS)[number];

export const WIDTH_LABEL: Record<DashboardWidth, string> = {
  quarter: "Quarter",
  third: "Third",
  half: "Half",
  full: "Full",
};

export const KPI_SPAN: Record<DashboardWidth, string> = {
  quarter: "col-span-6 md:col-span-3",
  third: "col-span-6 md:col-span-4",
  half: "col-span-6 md:col-span-6",
  full: "col-span-6 md:col-span-12",
};

export const CHART_SPAN: Record<DashboardWidth, string> = {
  quarter: "col-span-12 md:col-span-3",
  third: "col-span-12 md:col-span-4",
  half: "col-span-12 md:col-span-6",
  full: "col-span-12 md:col-span-12",
};

export const WIREFRAME_SPAN: Record<DashboardWidth, string> = {
  quarter: "col-span-3",
  third: "col-span-4",
  half: "col-span-6",
  full: "col-span-12",
};
