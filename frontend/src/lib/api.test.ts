import { describe, expect, it } from "vitest";

import { ApiError, FALLBACK_MESSAGE, errorMessage } from "@/lib/api";

describe("errorMessage", () => {
  it("uses an ApiError message", () => {
    const error = new ApiError(422, "invalid", "That name is taken.");

    expect(errorMessage(error)).toBe("That name is taken.");
  });

  it("falls back for anything else", () => {
    expect(errorMessage(new Error("boom"))).toBe(FALLBACK_MESSAGE);
  });

  it("uses a caller fallback when given", () => {
    expect(errorMessage(null, "Try again later.")).toBe("Try again later.");
  });
});
