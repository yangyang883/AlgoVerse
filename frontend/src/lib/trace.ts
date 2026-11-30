import type { ExperimentResult, TraceEvent } from "../types/contracts";
export type Frame = { values: number[]; event: TraceEvent | null };
export const eventNames: Record<TraceEvent["type"], string> = {
  initial: "初始状态",
  compare: "比较",
  swap: "交换",
  write: "写入",
  pivot: "选择枢轴",
  complete: "排序完成",
};
// Only backend snapshots or explicitly described backend mutations are replayed.
// A missing/truncated trajectory is never filled by sorting on the client.
export function traceFrames(result: ExperimentResult): {
  frames: Frame[];
  warning: string;
} {
  const frames: Frame[] = [{ values: [...result.input], event: null }];
  let values = [...result.input];
  for (const event of result.trace) {
    if (event.array != null) {
      if (
        event.array.length !== values.length ||
        event.array.some((value) => !Number.isFinite(value))
      )
        return { frames, warning: "轨迹快照无效，已停止回放。" };
      values = [...event.array];
    } else if (event.type === "swap") {
      const [a, b] = event.indices ?? [];
      if (
        a == null ||
        b == null ||
        !validIndex(a, values) ||
        !validIndex(b, values)
      )
        return { frames, warning: "交换事件缺少有效索引，已停止回放。" };
      [values[a], values[b]] = [values[b], values[a]];
    } else if (event.type === "write") {
      const index = event.indices?.[0],
        value = event.metadata?.value;
      if (
        index == null ||
        !validIndex(index, values) ||
        typeof value !== "number" ||
        !Number.isFinite(value)
      )
        return { frames, warning: "写入事件缺少数据，已停止回放。" };
      values[index] = value;
    }
    frames.push({ values: [...values], event });
  }
  return {
    frames,
    warning: result.trace_truncated
      ? "后端轨迹已截断；仅回放已返回的事件。最终结果见下方验证区。"
      : "",
  };
}
function validIndex(index: number, values: number[]) {
  return Number.isInteger(index) && index >= 0 && index < values.length;
}
