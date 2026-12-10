import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchMock } = vi.hoisted(() => ({ fetchMock: vi.fn() }));

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {},
  apiFetch: (...args: unknown[]) => fetchMock(...args),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));

vi.mock("@/components/app/chart-canvas", () => ({
  ChartCanvas: () => null,
}));

import { ChartBuilder } from "@/app/(app)/charts/chart-builder";

const dataset = {
  id: "d1",
  name: "Late deliveries",
  question: "which vendors delivered late?",
  period_days: 90,
  saved_at: "2026-01-01T00:00:00Z",
  used_in: 0,
  charts: [],
};

function mockApi() {
  fetchMock.mockImplementation((path: string) => {
    if (path === "/datasets") return Promise.resolve([dataset]);
    if (path === "/charts/suggest") {
      return Promise.resolve({
        type: "bar",
        reason: "A label and a number read well as bars.",
        config: { type: "bar", x: "vendor_id", y: "po_units" },
      });
    }
    if (path === "/datasets/d1") {
      return Promise.resolve({
        ...dataset,
        columns: ["vendor_id", "vendor_name", "po_units"],
        rows: [[1, "Northwind Traders", 950]],
        row_count: 1,
      });
    }
    if (path === "/charts") {
      return Promise.resolve({ id: "c1" });
    }
    return Promise.reject(new Error(`unexpected ${path}`));
  });
}

async function renderBuilder() {
  render(<ChartBuilder initialDatasetId="d1" />);
  const type = await screen.findByLabelText("Chart type");
  await waitFor(() => expect(type).toHaveValue("bar"));
  return type;
}

beforeEach(() => {
  fetchMock.mockReset();
  mockApi();
});

describe("ChartBuilder", () => {
  it("Use suggestion changes the type fields but not the title or Dataset", async () => {
    const type = await renderBuilder();
    const datasetSelect = screen.getByLabelText("Dataset");
    const title = screen.getByLabelText("Title");
    expect(datasetSelect).toHaveValue("d1");
    expect(title).toHaveValue("Late deliveries");

    fireEvent.change(type, { target: { value: "single_number" } });
    expect(title).toHaveValue("Late deliveries");
    expect(datasetSelect).toHaveValue("d1");

    fireEvent.click(screen.getByRole("button", { name: "Use suggestion" }));

    await waitFor(() => expect(type).toHaveValue("bar"));
    expect(title).toHaveValue("Late deliveries");
    expect(datasetSelect).toHaveValue("d1");
  });

  it("saves a single number with the first-row default", async () => {
    const type = await renderBuilder();
    fireEvent.change(type, { target: { value: "single_number" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Chart" }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/charts",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const call = fetchMock.mock.calls.find(
      ([path]) => path === "/charts",
    ) as [string, RequestInit] | undefined;
    expect(JSON.parse(call?.[1].body as string).config).toEqual({
      type: "single_number",
      number_mode: "first",
    });
  });
});
