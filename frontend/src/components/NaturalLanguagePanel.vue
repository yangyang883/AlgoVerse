<script setup lang="ts">
import { computed, ref } from "vue";
import { api, ApiError, describeError } from "../lib/api";
import { algorithms, draftFromConfig } from "../lib/config";
import { changesBetween, displayValue, selectChanges } from "../lib/proposal";
import type { ExperimentConfig, ParseResult } from "../types/contracts";

const props = defineProps<{
  disabled: boolean;
  sessionId?: string;
  context?: ExperimentConfig | null;
}>();
const emit = defineEmits<{
  apply: [config: ExperimentConfig];
  busy: [value: boolean];
  pending: [value: boolean];
  expired: [];
}>();
const text = ref("");
const followUp = ref(false);
const loading = ref(false);
const error = ref("");
const proposal = ref<ParseResult | null>(null);
const baseline = ref<ExperimentConfig | null>(null);
const selected = ref<string[]>([]);
const changes = computed(() =>
  baseline.value && proposal.value
    ? changesBetween(baseline.value, proposal.value.config)
    : [],
);
const candidate = computed(() => {
  try {
    if (!proposal.value) return { config: null, error: "" };
    const config = baseline.value
      ? selectChanges(baseline.value, proposal.value.config, selected.value)
      : proposal.value.config;
    draftFromConfig(config);
    return { config, error: "" };
  } catch (cause) {
    return { config: null, error: describeError(cause) };
  }
});
function cancel() {
  proposal.value = null;
  emit("pending", false);
}
async function parse() {
  if (props.disabled || loading.value || !text.value.trim()) return;
  cancel();
  error.value = "";
  loading.value = true;
  emit("busy", true);
  try {
    baseline.value =
      followUp.value && props.sessionId && props.context
        ? JSON.parse(JSON.stringify(props.context))
        : null;
    const response = await api.parse(
      text.value.trim(),
      baseline.value ? props.sessionId : undefined,
    );
    draftFromConfig(response.config);
    proposal.value = response;
    // A follow-up changes only the fields explicitly selected by the person.
    selected.value = [];
    emit("pending", true);
  } catch (cause) {
    error.value =
      cause instanceof ApiError && cause.code === "CONTEXT_CONFLICT"
        ? `需求需要补充，请说明算法、输入或要修改的参数。HTTP ${cause.status} · 请求 ID：${cause.requestId}`
        : describeError(cause);
    if (
      cause instanceof ApiError &&
      ["SESSION_EXPIRED", "SESSION_NOT_FOUND"].includes(cause.code)
    )
      emit("expired");
  } finally {
    loading.value = false;
    emit("busy", false);
  }
}
function apply() {
  if (!candidate.value.config || props.disabled) return;
  emit("apply", JSON.parse(JSON.stringify(candidate.value.config)));
  followUp.value = true;
  cancel();
}
</script>

<template>
  <section class="nl-panel" aria-label="自然语言实验">
    <h3>用一句话创建实验</h3>
    <p class="small muted">
      描述排序需求，预览配置后再确认执行。知识问题可切换到“知识问答”。
    </p>
    <form @submit.prevent="parse">
      <label for="experiment-request">排序需求</label>
      <textarea
        id="experiment-request"
        v-model="text"
        rows="4"
        maxlength="2000"
        :disabled="disabled"
        placeholder="例如：用快速排序对 3、1、2 排序，使用随机枢轴，开启动画"
      />
      <label class="nl-followup">
        <input
          type="checkbox"
          v-model="followUp"
          :disabled="disabled || !sessionId || !context"
        />
        基于上次确认配置追问
      </label>
      <p v-if="followUp && sessionId" class="small muted">
        只采用你勾选的变化；右侧未确认编辑不作为上下文。
      </p>
      <button class="primary full" :disabled="disabled || !text.trim()">
        {{ loading ? "正在解析需求…" : "解析需求" }}
      </button>
    </form>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status" class="notice">
      正在请求模型，请稍候。此操作不会执行排序。
    </p>
    <section v-if="proposal" class="proposal" aria-label="解析配置预览">
      <h3>
        配置预览
        <span class="tag">{{
          proposal.source === "qwen" ? "Qwen 解析" : `${proposal.source} 来源`
        }}</span>
      </h3>
      <p class="small">尚未执行。采用后还需在右侧确认配置。</p>
      <template v-if="baseline">
        <p v-if="!changes.length" class="notice">
          模型未建议参数变化，可取消预览并继续使用原配置。
        </p>
        <label
          v-for="change in changes"
          :key="change.path"
          class="proposal-change"
        >
          <input
            type="checkbox"
            v-model="selected"
            :value="change.path"
            :disabled="disabled"
          />
          <span
            >{{ change.label
            }}<small
              >{{ displayValue(change.before) }} →
              {{ displayValue(change.after) }}</small
            ></span
          >
        </label>
      </template>
      <dl v-else class="proposal-details">
        <dt>算法</dt>
        <dd>
          {{
            algorithms.find((a) => a.id === proposal?.config.algorithm)?.label
          }}
        </dd>
        <dt>数据</dt>
        <dd>
          {{
            proposal.config.input?.values != null
              ? displayValue(proposal.config.input.values)
              : `${proposal.config.input?.size} 项 · ${displayValue(proposal.config.input?.distribution)}`
          }}
        </dd>
        <dt>随机种子</dt>
        <dd>{{ proposal.config.input?.seed }}</dd>
        <dt v-if="proposal.config.algorithm === 'quick_sort'">枢轴</dt>
        <dd v-if="proposal.config.algorithm === 'quick_sort'">
          {{
            displayValue(proposal.config.parameters?.pivot_strategy ?? "first")
          }}
          · 种子 {{ proposal.config.parameters?.seed ?? 42 }}
        </dd>
        <dt>动画</dt>
        <dd>{{ displayValue(proposal.config.visualization?.enabled) }}</dd>
      </dl>
      <p v-if="candidate.error" role="alert" class="notice error">
        {{ candidate.error }}
      </p>
      <div class="proposal-actions">
        <button
          class="primary"
          :disabled="
            disabled ||
            !candidate.config ||
            Boolean(baseline && !selected.length)
          "
          @click="apply"
        >
          采用配置
        </button>
        <button class="secondary" :disabled="disabled" @click="cancel">
          取消预览
        </button>
      </div>
    </section>
  </section>
</template>

<style scoped>
.nl-panel {
  padding: 20px;
  overflow-y: auto;
  flex: 1;
}
h3 {
  margin: 0 0 12px;
  font-size: 17px;
}
form > label {
  display: block;
  margin: 14px 0 8px;
  font-size: 12px;
}
textarea {
  width: 100%;
}
.nl-followup,
.proposal-change {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}
.proposal {
  margin-top: 24px;
  padding-top: 20px;
  border-top: 1px solid var(--line);
}
.proposal-change {
  margin: 16px 0;
  font-size: 13px;
}
.proposal-change small {
  display: block;
  color: var(--muted);
  margin-top: 5px;
  overflow-wrap: anywhere;
}
.proposal-details {
  display: grid;
  grid-template-columns: 65px minmax(0, 1fr);
  gap: 12px;
  font-size: 13px;
}
dt {
  color: var(--muted);
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.proposal-actions {
  display: flex;
  gap: 8px;
  margin-top: 20px;
}
.tag {
  display: inline-block;
  font-size: 10px;
}
</style>
