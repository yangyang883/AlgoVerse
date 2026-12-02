import { describe, expect, it } from "vitest";
import {
  buildConfig,
  draftFromConfig,
  initialDraft,
} from "../../src/lib/config";
import { changesBetween, selectChanges } from "../../src/lib/proposal";

describe("reviewing model suggestions", () => {
  const base = buildConfig({
    ...initialDraft(),
    inputMode: "generated",
    size: 20,
  });
  it("only applies selected changes, preserving unrelated model drift", () => {
    const candidate = {
      ...base,
      input: { ...base.input!, size: 30, seed: 999 },
    };
    expect(changesBetween(base, candidate).map((c) => c.path)).toEqual([
      "input.size",
      "input.seed",
    ]);
    const chosen = selectChanges(base, candidate, ["input.size"]);
    expect(chosen.input).toEqual({ ...base.input, size: 30 });
    expect(base.input?.size).toBe(20);
  });
  it("preserves empty arrays, optional quicksort defaults and metric subsets", () => {
    const config = {
      ...base,
      algorithm: "quick_sort" as const,
      parameters: {},
      input: { ...base.input!, values: [], size: 0 },
      metrics: ["comparisons" as const],
    };
    expect(buildConfig(draftFromConfig(config))).toEqual(config);
  });
  it("rejects unsafe model integers instead of silently rounding", () => {
    expect(() =>
      draftFromConfig({
        ...base,
        input: { ...base.input!, seed: 9007199254740992 },
      }),
    ).toThrow("安全整数");
  });
  it("updates size with selected manual values and removes obsolete quicksort parameters", () => {
    const quick = {
      ...base,
      algorithm: "quick_sort" as const,
      parameters: { pivot_strategy: "random", seed: 7 },
    };
    const candidate = {
      ...base,
      input: { ...base.input!, values: [3, 1], size: 2 },
    };
    const chosen = selectChanges(quick, candidate, [
      "algorithm",
      "input.values",
    ]);
    expect(chosen.parameters).toEqual({});
    expect(chosen.input?.size).toBe(2);
  });
});
