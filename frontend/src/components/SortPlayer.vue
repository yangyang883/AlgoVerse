<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import type { ExperimentResult } from "../types/contracts";
import { eventNames, traceFrames } from "../lib/trace";
const props = defineProps<{ result: ExperimentResult | null }>();
const index = ref(0),
  speed = ref(1),
  playing = ref(false);
let timer: ReturnType<typeof setTimeout> | undefined;
const replay = computed(() =>
  props.result ? traceFrames(props.result) : { frames: [], warning: "" },
);
const frames = computed(() => replay.value.frames);
const frame = computed(() => frames.value[index.value]);
const canPlay = computed(
  () =>
    Boolean(props.result?.config.visualization?.enabled) &&
    frames.value.length > 1 &&
    props.result!.input.length <= 40,
);
const last = computed(() => Math.max(0, frames.value.length - 1));
const eventLabel = computed(() =>
  frame.value?.event ? eventNames[frame.value.event.type] : "待播放",
);
const extent = computed(() => {
  const input = props.result?.input ?? [];
  return { min: Math.min(0, ...input), max: Math.max(1, ...input) };
});
const y = (value: number) =>
  26 +
  ((extent.value.max - value) / (extent.value.max - extent.value.min)) * 200;
const zero = computed(() => y(0));
const width = computed(
  () => 600 / Math.max(1, frame.value?.values.length ?? 1),
);
function pause() {
  playing.value = false;
  clearTimeout(timer);
}
function schedule() {
  clearTimeout(timer);
  if (!playing.value) return;
  timer = setTimeout(() => {
    if (index.value < last.value) index.value++;
    if (index.value >= last.value) pause();
    else schedule();
  }, 650 / speed.value);
}
function play() {
  if (!canPlay.value) return;
  if (index.value >= last.value) index.value = 0;
  playing.value = true;
  schedule();
}
function step() {
  pause();
  if (canPlay.value && index.value < last.value) index.value++;
}
function reset() {
  pause();
  index.value = 0;
}
function seek(event: Event) {
  pause();
  index.value = Number((event.target as HTMLInputElement).value);
}
watch(() => props.result, reset);
watch(speed, schedule);
onBeforeUnmount(pause);
defineExpose({ pause });
</script>

<template>
  <section class="player panel" aria-label="排序动画">
    <div class="panel-heading">
      <div>
        <span class="eyebrow">LIVE TRACE</span>
        <h2>排序可视化</h2>
      </div>
      <span class="tag" data-testid="event-label">{{ eventLabel }}</span>
    </div>
    <div v-if="!result" class="empty-chart">
      <div class="empty-icon">↔</div>
      <h3>从一个实验开始</h3>
      <p>
        在右侧编辑并确认配置，再运行实验。<br />这里将逐步回放后端实际执行的排序轨迹。
      </p>
    </div>
    <div v-else-if="!canPlay" class="empty-chart">
      <div class="empty-icon">≡</div>
      <h3>结果已返回</h3>
      <p>本次未提供可播放轨迹。可开启动画并使用不超过 40 个元素重试。</p>
    </div>
    <svg
      v-else
      viewBox="0 0 660 280"
      role="img"
      aria-label="真实排序轨迹柱状图"
      class="sort-chart"
      data-testid="sort-chart"
    >
      <line x1="28" :y1="zero" x2="632" :y2="zero" stroke="#dfe3ee" />
      <text
        v-if="frame?.values.length === 0"
        x="330"
        y="135"
        text-anchor="middle"
        fill="#7b8297"
      >
        空数组：无需排序
      </text>
      <g
        v-for="(value, i) in frame?.values ?? []"
        :key="i"
        :data-index="i"
        :data-value="value"
        class="bar-group"
      >
        <rect
          :x="30 + i * width + 3"
          :y="Math.min(y(value), zero)"
          :width="Math.max(2, width - 6)"
          :height="Math.max(2, Math.abs(y(value) - zero))"
          rx="4"
          :class="[
            'bar',
            frame?.event?.type === 'complete'
              ? 'complete'
              : frame?.event?.indices?.includes(i)
                ? frame?.event?.type
                : '',
          ]"
          :style="{ transitionDuration: `${Math.min(300, 500 / speed)}ms` }"
        />
        <text
          :x="30 + (i + 0.5) * width"
          :y="value >= 0 ? y(value) - 7 : y(value) + 15"
          text-anchor="middle"
          :font-size="frame!.values.length > 20 ? 8 : 12"
          fill="#49506b"
        >
          {{ value }}
        </text>
        <text
          :x="30 + (i + 0.5) * width"
          y="266"
          text-anchor="middle"
          font-size="9"
          fill="#9299ad"
        >
          {{ i }}
        </text>
      </g>
    </svg>
    <div class="trace-meta">
      <span data-testid="step-counter">事件 {{ index }} / {{ last }}</span
      ><span>{{
        frame?.event?.indices?.length
          ? `索引 ${frame.event.indices.join("、")}`
          : "真实执行记录"
      }}</span>
    </div>
    <input
      class="timeline"
      aria-label="回放进度"
      type="range"
      min="0"
      :max="last"
      :value="index"
      :disabled="!canPlay"
      @input="seek"
    />
    <div class="play-controls">
      <button
        class="primary"
        :disabled="!canPlay"
        @click="playing ? pause() : play()"
      >
        {{
          playing ? "Ⅱ 暂停" : index >= last && canPlay ? "↻ 重播" : "▶ 播放"
        }}
      </button>
      <button
        class="secondary"
        :disabled="!canPlay || index >= last"
        @click="step"
      >
        单步 →
      </button>
      <button
        class="icon-button"
        :disabled="!canPlay"
        @click="reset"
        aria-label="重置动画"
      >
        ↺ 重置
      </button>
      <label class="speed-label"
        >速度
        <select v-model.number="speed" aria-label="播放速度">
          <option v-for="n in [0.25, 0.5, 1, 2, 4, 8]" :key="n" :value="n">
            {{ n }}×
          </option>
        </select></label
      >
    </div>
    <div class="legend">
      <span><i class="compare" />比较</span><span><i class="swap" />交换</span
      ><span><i class="write" />写入</span><span><i class="pivot" />枢轴</span
      ><span><i class="complete" />完成</span>
    </div>
    <p v-if="replay.warning" class="notice warning" role="status">
      {{ replay.warning }}
    </p>
    <details
      v-if="frame?.event && Object.keys(frame.event.metadata ?? {}).length"
      class="metadata"
    >
      <summary>查看当前事件元数据</summary>
      <pre>{{ JSON.stringify(frame.event.metadata, null, 2) }}</pre>
    </details>
  </section>
</template>
