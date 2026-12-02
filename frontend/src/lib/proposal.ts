import type { ExperimentConfig } from "../types/contracts";
import { algorithms, draftFromConfig } from "./config";

const fields = {
  algorithm: "排序算法",
  "input.values": "输入数组 / 数据来源",
  "input.size": "数据规模",
  "input.distribution": "数据分布",
  "input.seed": "数据随机种子",
  "parameters.pivot_strategy": "枢轴策略",
  "parameters.seed": "枢轴随机种子",
  "visualization.enabled": "排序动画",
  metrics: "请求指标",
};
export type Change = {
  path: string;
  label: string;
  before: unknown;
  after: unknown;
};
function read(config: ExperimentConfig, path: string): unknown {
  return path
    .split(".")
    .reduce<unknown>(
      (value, key) => (value as Record<string, unknown> | undefined)?.[key],
      config,
    );
}
export function changesBetween(
  before: ExperimentConfig,
  after: ExperimentConfig,
): Change[] {
  return Object.entries(fields)
    .filter(([path]) => !(path === "input.size" && after.input?.values != null))
    .filter(
      ([path]) =>
        JSON.stringify(read(before, path)) !==
        JSON.stringify(read(after, path)),
    )
    .map(([path, label]) => ({
      path,
      label,
      before: read(before, path),
      after: read(after, path),
    }));
}
export function selectChanges(
  base: ExperimentConfig,
  proposal: ExperimentConfig,
  selected: string[],
): ExperimentConfig {
  const result: ExperimentConfig = JSON.parse(JSON.stringify(base));
  for (const change of changesBetween(base, proposal)) {
    if (!selected.includes(change.path)) continue;
    const parts = change.path.split(".");
    let target = result as Record<string, unknown>;
    for (const key of parts.slice(0, -1)) {
      target[key] ??= {};
      target = target[key] as Record<string, unknown>;
    }
    const key = parts.at(-1)!;
    if (change.after === undefined) delete target[key];
    else target[key] = JSON.parse(JSON.stringify(change.after));
  }
  if (result.algorithm !== "quick_sort") result.parameters = {};
  if (result.input?.values != null)
    result.input.size = result.input.values.length;
  draftFromConfig(result);
  return result;
}
export function displayValue(value: unknown): string {
  if (value == null) return "默认 / 后端生成";
  if (typeof value === "boolean") return value ? "开启" : "关闭";
  return (
    algorithms.find((a) => a.id === value)?.label ??
    { random: "随机", sorted: "有序", reversed: "逆序", first: "首元素" }[
      String(value)
    ] ??
    (Array.isArray(value) ? `[${value.join(", ")}]` : String(value))
  );
}
