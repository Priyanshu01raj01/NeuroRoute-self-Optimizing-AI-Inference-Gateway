import { describe, expect, it } from "vitest";
import { fmtMs, fmtPct, fmtRelChange, fmtUsd, prettyTask, timeAgo } from "./format";
import { SERIES, modelColor } from "./colors";

describe("format", () => {
  it("formats percentages", () => {
    expect(fmtPct(0.1234)).toBe("12.3%");
    expect(fmtPct(null)).toBe("—");
  });
  it("formats latency", () => {
    expect(fmtMs(432.4)).toBe("432 ms");
    expect(fmtMs(2345)).toBe("2.35 s");
  });
  it("formats tiny and large costs", () => {
    expect(fmtUsd(0)).toBe("$0");
    expect(fmtUsd(0.00432)).toBe("$0.00432");
    expect(fmtUsd(0.0000123)).toBe("$1.2e-5");
    expect(fmtUsd(12.3456)).toBe("$12.35");
    expect(fmtUsd(-0.5)).toBe("-$0.500");
  });
  it("formats relative change and tasks", () => {
    expect(fmtRelChange(-0.256)).toBe("-25.6%");
    expect(fmtRelChange(0.1)).toBe("+10.0%");
    expect(prettyTask("long_context")).toBe("long context");
    expect(timeAgo(100, 130)).toBe("30s ago");
  });
});

describe("model colours", () => {
  it("are stable per model and follow fixed slot order", () => {
    expect(modelColor("NeuroFast")).toBe(SERIES[0]);
    expect(modelColor("NeuroCode")).toBe(SERIES[3]);
    const a = modelColor("CustomA");
    expect(modelColor("CustomA")).toBe(a);
    expect(a).toBe(SERIES[4]);
  });
});
