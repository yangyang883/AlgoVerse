import type { ExperimentConfig } from "../types/contracts";
export type Algorithm = NonNullable<ExperimentConfig["algorithm"]>;
export const algorithms: {
  id: Algorithm;
  label: string;
  english: string;
  description: string;
}[] = [
  {
    id: "bubble_sort",
    label: "冒泡排序",
    english: "Bubble sort",
    description: "相邻比较，逐步交换。观察较大的数如何向右移动。",
  },
  {
    id: "insertion_sort",
    label: "插入排序",
    english: "Insertion sort",
    description: "将元素插入已有序区间，通过写入事件观察移位过程。",
  },
  {
    id: "quick_sort",
    label: "快速排序",
    english: "Quick sort",
    description: "选择枢轴、划分区间，观察不同枢轴策略的执行轨迹。",
  },
  {
    id: "merge_sort",
    label: "归并排序",
    english: "Merge sort",
    description: "分解区间再合并，观察比较与写入构成的排序过程。",
  },
];
export type Draft = {
  algorithm: Algorithm;
  inputMode: "manual" | "generated";
  values: string;
  size: number;
  seed: number;
  distribution: "random" | "sorted" | "reversed";
  pivotStrategy: "first" | "random";
  pivotSeed: number;
  visualization: boolean;
  sourceConfig?: ExperimentConfig;
};
export const initialDraft = (): Draft => ({
  algorithm: "bubble_sort",
  inputMode: "manual",
  values: "38, 16, 52, 8, 29, 45, 12, 34",
  size: 12,
  seed: 42,
  distribution: "random",
  pivotStrategy: "first",
  pivotSeed: 7,
  visualization: true,
});
export function parseValues(text: string): number[] {
  if (!text.trim() || text.trim() === "[]") return [];
  const tokens = text
    .replace(/，/g, ",")
    .split(",")
    .map((value) => value.trim());
  if (
    tokens.some(
      (value) =>
        !/^[+-]?\d+$/.test(value) || !Number.isSafeInteger(Number(value)),
    )
  )
    throw new Error("请输入逗号分隔的安全整数；不支持空项、小数或科学计数法。");
  return tokens.map(Number);
}
export function buildConfig(draft: Draft): ExperimentConfig {
  const values =
    draft.inputMode === "manual" ? parseValues(draft.values) : null;
  const size = values?.length ?? draft.size;
  if (!Number.isSafeInteger(size) || size < 0 || size > 2000)
    throw new Error("数据规模必须是 0–2000 的整数。");
  if (
    !Number.isSafeInteger(draft.seed) ||
    (draft.algorithm === "quick_sort" && !Number.isSafeInteger(draft.pivotSeed))
  )
    throw new Error("随机种子必须是安全整数。");
  if (draft.visualization && size > 40)
    throw new Error("动画最多支持 40 个元素。请减小规模或关闭动画。");
  let parameters: Record<string, unknown> = {};
  if (draft.algorithm === "quick_sort") {
    const original =
      draft.sourceConfig?.algorithm === "quick_sort"
        ? (draft.sourceConfig.parameters ?? {})
        : null;
    parameters = { ...original };
    if (
      !original ||
      "pivot_strategy" in original ||
      draft.pivotStrategy !== "first"
    )
      parameters.pivot_strategy = draft.pivotStrategy;
    if (!original || "seed" in original || draft.pivotSeed !== 42)
      parameters.seed = draft.pivotSeed;
  }
  return {
    schema_version: "1.0",
    algorithm: draft.algorithm,
    mode: "experiment",
    input: { values, size, distribution: draft.distribution, seed: draft.seed },
    parameters,
    visualization: { enabled: draft.visualization },
    metrics: draft.sourceConfig?.metrics ?? [
      "comparisons",
      "swaps",
      "elapsed_ms",
    ],
  };
}

export function draftFromConfig(config: ExperimentConfig): Draft {
  if (!algorithms.some((item) => item.id === config.algorithm))
    throw new Error("该算法尚不支持执行，请使用知识问答了解原理。");
  const input = config.input;
  const draft: Draft = {
    ...initialDraft(),
    algorithm: config.algorithm!,
    inputMode: input?.values == null ? "generated" : "manual",
    values: input?.values?.join(", ") ?? "",
    size: input?.size ?? 20,
    seed: input?.seed ?? 42,
    distribution: input?.distribution ?? "random",
    pivotStrategy: (config.parameters?.pivot_strategy ??
      "first") as Draft["pivotStrategy"],
    pivotSeed: (config.parameters?.seed ?? 42) as number,
    visualization: config.visualization?.enabled ?? true,
    sourceConfig: JSON.parse(JSON.stringify(config)),
  };
  buildConfig(draft); // Reject unsafe integers and unsupported visualization sizes.
  return draft;
}
export function revisions(config: ExperimentConfig): Record<string, unknown> {
  return {
    algorithm: config.algorithm,
    "input.values": config.input?.values,
    ...(config.input?.values == null
      ? { "input.size": config.input?.size }
      : {}),
    "input.seed": config.input?.seed,
    "input.distribution": config.input?.distribution,
    "visualization.enabled": config.visualization?.enabled,
    metrics: config.metrics,
    ...Object.fromEntries(
      Object.entries(config.parameters ?? {}).map(([key, value]) => [
        `parameters.${key}`,
        value,
      ]),
    ),
  };
}
// Server normalization changes property order; equality must not depend on it.
export const fingerprint = (config: ExperimentConfig) =>
  JSON.stringify(config, (_key, value) =>
    value && typeof value === "object" && !Array.isArray(value)
      ? Object.fromEntries(
          Object.keys(value)
            .sort()
            .map((key) => [key, value[key]]),
        )
      : value,
  );
