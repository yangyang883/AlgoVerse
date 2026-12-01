import { describe, expect, it } from "vitest";
import { traceFrames } from "../../src/lib/trace";
import type { ExperimentResult, TraceEvent } from "../../src/types/contracts";
// Protocol unit fixtures only. Browser integration gets all trajectories from /run.
const result = (trace: TraceEvent[], truncated = false): ExperimentResult => ({
  run_id: "unit",
  status: "completed",
  config: {},
  input: [2, -1, 2],
  output: [-1, 2, 2],
  metrics: {},
  validation: { valid: true },
  trace,
  trace_truncated: truncated,
  created_at: "",
});
describe("backend trajectory replay", () => {
  it("uses snapshots as authoritative state and preserves writes with duplicates", () => {
    const replay = traceFrames(
      result([{ step: 1, type: "write", array: [2, 2, 2], indices: [1] }]),
    );
    expect(replay.frames[1].values).toEqual([2, 2, 2]);
  });
  it("replays explicit swap/write metadata without snapshots and leaves compare/pivot unchanged", () => {
    const replay = traceFrames(
      result([
        { step: 1, type: "swap", indices: [0, 1] },
        { step: 2, type: "pivot", indices: [1] },
        { step: 3, type: "write", indices: [2], metadata: { value: -3 } },
      ]),
    );
    expect(replay.frames.map((frame) => frame.values)).toEqual([
      [2, -1, 2],
      [-1, 2, 2],
      [-1, 2, 2],
      [-1, 2, -3],
    ]);
  });
  it("does not invent completion for truncated or missing traces", () => {
    const replay = traceFrames(
      result([{ step: 1, type: "compare", indices: [0, 1] }], true),
    );
    expect(replay.warning).toContain("截断");
    expect(replay.frames.at(-1)?.values).toEqual([2, -1, 2]);
    expect(traceFrames(result([])).frames).toHaveLength(1);
  });
  it("stops at malformed mutations instead of corrupting animation state", () => {
    expect(
      traceFrames(
        result([
          { step: 1, type: "write", indices: [9], metadata: { value: 3 } },
        ]),
      ).frames,
    ).toHaveLength(1);
    expect(
      traceFrames(result([{ step: 1, type: "swap", indices: [-1, 2] }]))
        .warning,
    ).toContain("索引");
  });
});
