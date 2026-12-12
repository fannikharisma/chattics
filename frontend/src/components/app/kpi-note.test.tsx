import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { KpiNote } from "@/components/app/kpi-note";

describe("KpiNote", () => {
  it("names the used KPI without implying an approval step", () => {
    render(<KpiNote kpiName="Late deliveries" />);

    expect(screen.getByText(/Used KPI:/)).toBeInTheDocument();
    expect(screen.getByText("Late deliveries")).toBeInTheDocument();
    expect(screen.queryByText(/approved/i)).not.toBeInTheDocument();
  });

  it("says a KPI was used when the name is missing", () => {
    render(<KpiNote kpiName={null} />);

    expect(screen.getByText("Used a KPI.")).toBeInTheDocument();
  });
});
