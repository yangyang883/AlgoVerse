import { describe, expect, it } from "vitest";
import {
  buildConfig,
  fingerprint,
  initialDraft,
  parseValues,
  revisions,
} from "../../src/lib/config";
describe("configuration validation", () => {
  it("keeps negative and duplicate integers and accepts an empty array", () => {
    expect(parseValues("3， -2, 3, 0")).toEqual([3, -2, 3, 0]);
    expect(parseValues("")).toEqual([]);
    expect(parseValues("[]")).toEqual([]);
  });
  it.each(["3,,2", "1,", "1.2,3", "1e3,2", "9007199254740992"])(
    "rejects malformed input %s",
    (value) => expect(() => parseValues(value)).toThrow(),
  );
  it("enforces animation and execution limits independently", () => {
    const draft = {
      ...initialDraft(),
      inputMode: "generated" as const,
      size: 41,
    };
    expect(() => buildConfig(draft)).toThrow("40");
    expect(buildConfig({ ...draft, visualization: false }).input?.size).toBe(
      41,
    );
    expect(() =>
      buildConfig({ ...draft, visualization: false, size: 2001 }),
    ).toThrow("2000");
  });
  it("removes quick parameters on algorithm switching and retains seeds", () => {
    const draft = {
      ...initialDraft(),
      algorithm: "quick_sort" as const,
      pivotStrategy: "random" as const,
    };
    expect(buildConfig(draft).parameters).toEqual({
      pivot_strategy: "random",
      seed: 7,
    });
    expect(
      buildConfig({ ...draft, algorithm: "merge_sort" }).parameters,
    ).toEqual({});
    expect(revisions(buildConfig(draft))["input.seed"]).toBe(42);
  });
  it("compares normalized server configurations independently of property order", () => {
    const config = buildConfig(initialDraft());
    const server = {
      ...config,
      input: {
        size: 8,
        distribution: "random" as const,
        seed: 42,
        values: config.input!.values,
      },
    };
    expect(fingerprint(config)).toBe(fingerprint(server));
    expect(revisions(config)).not.toHaveProperty("input.size");
    expect(
      revisions(buildConfig({ ...initialDraft(), inputMode: "generated" })),
    ).toHaveProperty("input.size", 12);
  });
});
