import { describe, expect, it } from "vitest";

import {
  defaultChartConfig,
  singleNumberValue,
  toEChartsOption,
  type ChartConfig,
} from "@/lib/charts";

const columns = ["vendor_id", "vendor_name", "po_units"];
const rows = [
  [1, "Northwind Traders", 950],
  [2, "Globex GmbH", "880"],
  [3, "Acme Components", null],
];

describe("toEChartsOption", () => {
  it("maps a bar config to an ordered category axis and numeric series", () => {
    const option = toEChartsOption(
      { type: "bar", x: "vendor_name", y: "po_units" },
      columns,
      rows,
    );

    expect(option?.xAxis?.data).toEqual([
      "Northwind Traders",
      "Globex GmbH",
      "Acme Components",
    ]);
    expect(option?.series?.[0].type).toBe("bar");
    expect(option?.series?.[0].data).toEqual([950, 880, null]);
  });

  it("maps a line config and converts numeric strings", () => {
    const option = toEChartsOption(
      { type: "line", x: "vendor_id", y: "po_units" },
      columns,
      rows,
    );

    expect(option?.series?.[0].type).toBe("line");
    expect(option?.xAxis?.data).toEqual(["1", "2", "3"]);
    expect(option?.series?.[0].data).toEqual([950, 880, null]);
  });

  it("maps a pie config to name/value pairs and tolerates empty values", () => {
    const option = toEChartsOption(
      { type: "pie", slices: "vendor_name", slice_size: "po_units" },
      columns,
      rows,
    );

    expect(option?.series?.[0].type).toBe("pie");
    expect(option?.series?.[0].data).toEqual([
      { name: "Northwind Traders", value: 950 },
      { name: "Globex GmbH", value: 880 },
      { name: "Acme Components", value: 0 },
    ]);

    expect(() =>
      toEChartsOption(
        { type: "pie", slices: "missing", slice_size: "po_units" },
        columns,
        rows,
      ),
    ).not.toThrow();
  });

  it("returns no chart option for a single number", () => {
    expect(toEChartsOption({ type: "single_number" }, columns, rows)).toBeNull();
  });
});

describe("defaultChartConfig", () => {
  it("defaults a single number to its first row", () => {
    expect(defaultChartConfig("single_number")).toEqual({
      type: "single_number",
      number_mode: "first",
    });
    expect(defaultChartConfig("bar")).toEqual({ type: "bar" });
  });
});

describe("singleNumberValue", () => {
  it("returns the first row value or the total", () => {
    const first: ChartConfig = { type: "single_number", number_mode: "first" };
    const total: ChartConfig = { type: "single_number", number_mode: "total" };

    expect(singleNumberValue(first, columns, rows)).toBe(950);
    expect(singleNumberValue(total, columns, rows)).toBe(1830);
  });

  it("uses the chosen number column and returns null when empty", () => {
    expect(
      singleNumberValue(
        { type: "single_number", number_mode: "total", y: "po_units" },
        columns,
        rows,
      ),
    ).toBe(1830);
    expect(
      singleNumberValue({ type: "single_number", number_mode: "first" }, [], []),
    ).toBeNull();
  });
});
