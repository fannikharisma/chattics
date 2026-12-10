import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { KpiCard } from "@/components/app/kpi-card";

describe("KpiCard", () => {
  it("shows the value and the period", () => {
    render(<KpiCard label="Late deliveries" value={42} period="Last 90 days" />);

    expect(screen.getByText("Late deliveries")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
    expect(screen.getByText("Last 90 days")).toBeInTheDocument();
  });

  it("shows a dash, not NaN, for an empty value", () => {
    render(<KpiCard label="Late deliveries" value={null} />);

    expect(screen.getByText("—")).toBeInTheDocument();
  });
});
