import { describe, expect, it } from "vitest";
import { formatRisk } from "./format";

describe("formatRisk", () => {
  it("shows the backend's stored value (4 decimals) without further rounding", () => {
    // values observed from the live backend: DEMO-001 (1.625, 1.6875) and the CASE-UI-001 test case (1.5, 1.6667)
    expect(formatRisk(1.625)).toBe("1.625");
    expect(formatRisk(1.6875)).toBe("1.6875");
    expect(formatRisk(1.6667)).toBe("1.6667");
    expect(formatRisk(1.5)).toBe("1.5");
    expect(formatRisk(2)).toBe("2");
  });
  it("renders missing values as a dash", () => {
    expect(formatRisk(null)).toBe("—");
    expect(formatRisk(undefined)).toBe("—");
  });
});
