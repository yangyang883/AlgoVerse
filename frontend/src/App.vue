<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import type {
  ConversationState,
  ExperimentConfig,
  ExperimentResult,
  ParseResult,
} from "./types/contracts";
import { api, ApiError, describeError } from "./lib/api";
import {
  algorithms,
  buildConfig,
  fingerprint,
  initialDraft,
  revisions,
} from "./lib/config";
import SortPlayer from "./components/SortPlayer.vue";

const draft = reactive(initialDraft());
const naturalText = ref("");
const pendingParse = ref<ParseResult | null>(null);
const parsedConfig = ref<ExperimentConfig | null>(null);
const parsedDraft = ref("");
const health = ref("检查中"),
  error = ref(""),
  chatError = ref(""),
  configError = ref("");
const operation = ref(""),
  session = ref<ConversationState | null>(null);
const confirmed = ref<ExperimentConfig | null>(null),
  result = ref<ExperimentResult | null>(null);
const message = ref(""),
  lookupId = ref(""),
  lookupStatus = ref(""),
  chatList = ref<HTMLElement>();
const reportText = ref("");
const player = ref<InstanceType<typeof SortPlayer>>();
type Message = {
  id: number;
  role: "user" | "assistant";
  text: string;
  sources?: string[];
};
const messages = ref<Message[]>([]);
let messageId = 0;
const busy = computed(() => Boolean(operation.value));
const selected = computed(
  () => algorithms.find((item) => item.id === draft.algorithm)!,
);
const currentConfig = computed(() => {
  try {
    if (parsedConfig.value && parsedDraft.value === JSON.stringify(draft))
      return parsedConfig.value;
    return buildConfig(draft);
  } catch {
    return null;
  }
});
const dirty = computed(
  () =>
    !confirmed.value ||
    !currentConfig.value ||
    fingerprint(currentConfig.value) !== fingerprint(confirmed.value),
);
const resultLabel = computed(
  () =>
    algorithms.find((item) => item.id === result.value?.config.algorithm)
      ?.label ?? "",
);
const metricLabels: Record<string, string> = {
  comparisons: "比较次数",
  swaps: "交换次数",
  writes: "写入次数",
  max_recursion_depth: "最大递归深度",
  elapsed_ms: "执行耗时 / ms",
};

async function checkHealth() {
  try {
    health.value = (await api.health()).status === "ok" ? "已连接" : "异常";
  } catch {
    health.value = "未连接";
  }
}
onMounted(checkHealth);
function handleError(cause: unknown) {
  if (
    cause instanceof ApiError &&
    ["SESSION_EXPIRED", "CONTEXT_CONFLICT", "CONFIG_CONFLICT"].includes(
      cause.code,
    )
  ) {
    session.value = null;
    confirmed.value = null;
  }
  return describeError(cause);
}
async function parseText() {
  if (busy.value || !naturalText.value.trim()) return;
  configError.value = "";
  pendingParse.value = null;
  operation.value = "parse";
  try {
    pendingParse.value = await api.parse(naturalText.value.trim());
  } catch (cause) {
    configError.value = describeError(cause);
  } finally {
    operation.value = "";
  }
}

async function confirmParsed() {
  const parsed = pendingParse.value;
  if (busy.value || !parsed?.session_id) return;
  const config = parsed.config;
  Object.assign(draft, {
    algorithm: config.algorithm,
    inputMode: config.input?.values == null ? "generated" : "manual",
    values: config.input?.values?.join(", ") ?? "",
    size: config.input?.size ?? 20,
    distribution: config.input?.distribution ?? "random",
    seed: config.input?.seed ?? 42,
    pivotStrategy: config.parameters?.pivot_strategy ?? "first",
    pivotSeed: config.parameters?.seed ?? 7,
    visualization: config.visualization?.enabled ?? true,
  });
  parsedConfig.value = config;
  parsedDraft.value = JSON.stringify(draft);
  session.value = {
    session_id: parsed.session_id,
    current_algorithm: config.algorithm,
    last_config: config,
  };
  confirmed.value = config;
  pendingParse.value = null;
}

async function confirmConfig() {
  if (busy.value) return;
  configError.value = "";
  error.value = "";
  operation.value = "confirm";
  player.value?.pause();
  try {
    const config = currentConfig.value ?? buildConfig(draft);
    // The revision API cannot remove quick-sort parameter keys. Start a fresh
    // session when switching away instead of submitting invalid leftovers.
    const removed = Object.keys(
      session.value?.last_config?.parameters ?? {},
    ).some((key) => !(key in (config.parameters ?? {})));
    const next =
      session.value && !removed
        ? await api.revise(session.value.session_id, revisions(config))
        : await api.start(config);
    if (!next.last_config) throw new Error("后端未返回确认配置，请重试。");
    session.value = next;
    confirmed.value = next.last_config;
  } catch (cause) {
    configError.value = handleError(cause);
  } finally {
    operation.value = "";
  }
}
async function run() {
  if (busy.value || pendingParse.value || dirty.value || !confirmed.value || !session.value) return;
  operation.value = "run";
  error.value = "";
  lookupStatus.value = "";
  player.value?.pause();
  try {
    reportText.value = "";
    result.value = await api.run(confirmed.value, session.value.session_id);
    session.value = { ...session.value, last_run_id: result.value.run_id };
    lookupId.value = result.value.run_id;
  } catch (cause) {
    error.value = handleError(cause);
  } finally {
    operation.value = "";
  }
}
async function loadReport() {
  if (busy.value || !result.value) return;
  operation.value = "report";
  error.value = "";
  try {
    reportText.value = (await api.report(result.value.run_id)).explanation;
  } catch (cause) {
    error.value = describeError(cause);
  } finally {
    operation.value = "";
  }
}

async function loadRun() {
  if (busy.value || !lookupId.value.trim()) return;
  operation.value = "lookup";
  error.value = "";
  lookupStatus.value = "";
  player.value?.pause();
  try {
    reportText.value = "";
    result.value = await api.load(lookupId.value.trim());
    lookupStatus.value =
      "已从 SQLite 回查。画面与指标对应此历史实验；右侧编辑配置保持不变。";
  } catch (cause) {
    error.value = handleError(cause);
  } finally {
    operation.value = "";
  }
}
async function sendMessage() {
  const text = message.value.trim();
  if (busy.value || !text) return;
  if (text.length > 2000) {
    chatError.value = "问题不能超过 2000 个字符。";
    return;
  }
  operation.value = "chat";
  chatError.value = "";
  messages.value.push({ id: ++messageId, role: "user", text });
  message.value = "";
  await nextTick();
  chatList.value?.scrollTo({ top: chatList.value.scrollHeight });
  try {
    if (!session.value)
      session.value = await api.start(
        confirmed.value ?? buildConfig(initialDraft()),
      );
    const response = await api.chat(text, session.value.session_id);
    session.value = response.state;
    messages.value.push({
      id: ++messageId,
      role: "assistant",
      text: response.answer,
      sources: response.sources,
    });
  } catch (cause) {
    chatError.value = handleError(cause);
    message.value = text;
  } finally {
    operation.value = "";
    await nextTick();
    chatList.value?.scrollTo({
      top: chatList.value.scrollHeight,
      behavior: "smooth",
    });
  }
}
function onChatKey(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    void sendMessage();
  }
}
function metric(value: number, key: string) {
  return key === "elapsed_ms" ? value.toFixed(3) : String(value);
}
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <a class="brand" href="./" aria-label="AlgoVerse 首页"
        ><span class="brand-mark">A<span>·</span></span
        ><strong>AlgoVerse</strong><span class="brand-divider" /><span
          class="brand-subtitle"
          >算法实验工作台</span
        ></a
      >
      <div class="header-right">
        <span class="preview-tag">D7 PREVIEW</span
        ><button class="health" @click="checkHealth" aria-label="检查后端连接">
          <i :class="{ online: health === '已连接' }" />后端{{ health }}
        </button>
      </div>
    </header>
    <div class="intro">
      <div>
        <span class="eyebrow">EXPLORE · EXPERIMENT · UNDERSTAND</span>
        <h1>让算法的每一步，<span>看得见。</span></h1>
        <p>从一个问题开始，用真实实验探索排序的运行方式。</p>
      </div>
      <div class="intro-note">
        <span>01</span> 提问理解 <b>→</b> <span>02</span> 配置实验 <b>→</b>
        <span>03</span> 观察验证
      </div>
    </div>
    <main class="workspace">
      <aside class="chat-panel panel" aria-label="AI 聊天">
        <div class="panel-heading">
          <div class="assistant-title">
            <span class="assistant-icon">✧</span>
            <div>
              <h2>AI 学习助手</h2>
              <span class="muted small">算法知识，随时提问</span>
            </div>
          </div>
          <span class="tag">基础检索</span>
        </div>
        <div
          class="chat-list"
          ref="chatList"
          aria-live="polite"
          aria-relevant="additions"
        >
          <div class="welcome">
            <span class="eyebrow">LET'S EXPLORE</span>
            <h3>今天想理解<br />哪一种排序？</h3>
            <p>我会从算法知识库检索相关内容，并展示摘要及来源。</p>
            <p class="chat-scope">
              当前为基础检索摘要，非 Qwen 生成式回答。聊天不会自动修改实验配置。
            </p>
          </div>
          <div v-if="!messages.length" class="suggestions">
            <button
              v-for="question in [
                '快速排序最坏情况是什么？',
                '插入排序适合什么数据？',
                '归并排序为什么是稳定的？',
              ]"
              :key="question"
              @click="message = question"
              :disabled="busy"
            >
              {{ question }} <span>↗</span>
            </button>
          </div>
          <article
            v-for="item in messages"
            :key="item.id"
            :class="['message', item.role]"
            :data-testid="`message-${item.role}`"
          >
            <span class="message-author">{{
              item.role === "user" ? "你" : "知识库检索摘要"
            }}</span>
            <p>{{ item.text }}</p>
            <div v-if="item.sources?.length" class="sources">
              <span>检索来源</span
              ><code v-for="source in item.sources" :key="source">{{
                source
              }}</code>
            </div>
          </article>
          <p v-if="operation === 'chat'" class="typing" role="status">
            正在检索知识库…
          </p>
        </div>
        <div class="chat-compose">
          <p v-if="chatError" class="notice error" role="alert">
            {{ chatError }}
          </p>
          <label class="sr-only" for="chat-input">输入算法问题</label
          ><textarea
            id="chat-input"
            v-model="message"
            placeholder="询问算法原理、复杂度或适用场景…"
            rows="3"
            maxlength="2000"
            @keydown="onChatKey"
            :disabled="operation === 'chat'"
          />
          <div class="compose-footer">
            <span>Enter 发送 · Shift + Enter 换行</span
            ><button
              class="primary"
              @click="sendMessage"
              :disabled="busy || !message.trim()"
            >
              {{ operation === "chat" ? "检索中" : "发送 ↑" }}
            </button>
          </div>
        </div>
      </aside>
      <section class="experiment-column" aria-label="实验工作区">
        <div class="algorithm-tabs" role="group" aria-label="选择排序算法">
          <button
            v-for="algorithm in algorithms"
            :key="algorithm.id"
            :class="{ active: draft.algorithm === algorithm.id }"
            :aria-pressed="draft.algorithm === algorithm.id"
            :disabled="busy"
            @click="
              draft.algorithm = algorithm.id;
              player?.pause();
            "
          >
            {{ algorithm.label }}
          </button>
        </div>
        <div class="algorithm-description">
          <span class="algorithm-number">{{
            String(
              algorithms.findIndex((item) => item.id === draft.algorithm) + 1,
            ).padStart(2, "0")
          }}</span>
          <div>
            <h2>{{ selected.english }}</h2>
            <p>{{ selected.description }}</p>
          </div>
        </div>
        <p v-if="result" class="result-context">
          当前回放：<strong>{{ resultLabel }}</strong> ·
          {{ result.input.length }} 个元素 ·
          {{ new Date(result.created_at).toLocaleTimeString() }}
          <span v-if="result.config.algorithm !== draft.algorithm"
            >（与待运行算法不同）</span
          >
        </p>
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
        <SortPlayer ref="player" :result="result" />
        <section class="panel results-panel" aria-label="指标与验证结果">
          <div class="panel-heading">
            <div>
              <span class="eyebrow">MEASURE & VERIFY</span>
              <h2>实验结果</h2>
            </div>
            <span
              v-if="result"
              :class="[
                'validation-badge',
                result.validation.valid ? 'valid' : 'invalid',
              ]"
              data-testid="validation"
              >{{ result.validation.valid ? "✓ 验证通过" : "✕ 验证失败" }}</span
            >
          </div>
          <div v-if="!result" class="empty-results">
            运行后展示真实指标、最终输出与后端验证结果。
          </div>
          <template v-else
            ><div class="metric-grid">
              <div
                v-for="(value, key) in result.metrics"
                :key="key"
                class="metric"
              >
                <span>{{ metricLabels[key] ?? key }}</span
                ><strong :data-testid="`metric-${key}`">{{
                  metric(value, key)
                }}</strong>
              </div>
            </div>
            <div class="array-result">
              <span>输入</span
              ><code data-testid="result-input"
                >[{{ result.input.join(", ") }}]</code
              >
            </div>
            <div class="array-result">
              <span>输出</span
              ><code data-testid="result-output"
                >[{{ result.output.join(", ") }}]</code
              >
            </div>
            <p
              v-if="result.validation.reason"
              :class="['notice', result.validation.valid ? '' : 'error']"
            >
              {{ result.validation.reason }}
            </p>
            <p class="small muted">
              状态：{{ result.status }} · 轨迹事件：{{ result.trace.length }} ·
              {{ result.trace_truncated ? "轨迹已截断" : "轨迹未截断" }}
            </p>
            <p class="run-id">
              RUN ID <code data-testid="run-id">{{ result.run_id }}</code>
            </p></template
          >
          <button v-if="result" class="secondary" :disabled="busy" @click="loadReport">
            查看运行解释
          </button>
          <pre v-if="reportText">{{ reportText }}</pre>
          <form class="lookup" @submit.prevent="loadRun">
            <label for="run-lookup">历史实验回查</label>
            <div>
              <input
                id="run-lookup"
                v-model="lookupId"
                placeholder="输入 run_id，从 SQLite 读取"
                :disabled="busy"
              /><button class="secondary" :disabled="busy || !lookupId.trim()">
                {{ operation === "lookup" ? "读取中…" : "回查" }}
              </button>
            </div>
            <p v-if="lookupStatus" class="notice success" role="status">
              {{ lookupStatus }}
            </p>
          </form>
        </section>
      </section>
      <aside class="config-panel panel" aria-label="实验配置">
        <div class="panel-heading">
          <div>
            <span class="eyebrow">EXPERIMENT SETUP</span>
            <h2>实验配置</h2>
          </div>
          <span :class="['tag', !dirty && 'confirmed']">{{
            dirty ? "待确认" : "已确认"
          }}</span>
        </div>
        <fieldset :disabled="busy">
          <legend class="sr-only">编辑实验参数</legend>
          <div class="field">
            <label>当前算法</label>
            <div class="selected-algorithm">
              {{ selected.label }} <span>↗</span>
            </div>
          </div>
          <div class="field">
            <label for="input-mode">数据来源</label
            ><select id="input-mode" v-model="draft.inputMode">
              <option value="manual">手动输入数组</option>
              <option value="generated">后端生成数据</option>
            </select>
          </div>
          <div v-if="draft.inputMode === 'manual'" class="field">
            <label for="values"
              >整数数组
              <span>{{ currentConfig?.input?.size ?? "—" }} 项</span></label
            ><textarea
              id="values"
              v-model="draft.values"
              rows="3"
              placeholder="例如 3, 1, 2"
            />
            <p class="field-help">
              逗号分隔，支持负数、重复值。留空表示空数组。
            </p>
          </div>
          <template v-else
            ><div class="field">
              <label for="size">数据规模</label
              ><input
                id="size"
                v-model.number="draft.size"
                type="number"
                min="0"
                max="2000"
                step="1"
              />
            </div>
            <div class="field">
              <label for="distribution">数据分布</label
              ><select id="distribution" v-model="draft.distribution">
                <option value="random">随机分布</option>
                <option value="sorted">已经有序</option>
                <option value="reversed">逆序排列</option>
              </select>
            </div></template
          >
          <div class="field">
            <label for="seed">数据随机种子</label
            ><input
              id="seed"
              v-model.number="draft.seed"
              type="number"
              step="1"
            />
            <p class="field-help">用于后端生成数据，固定种子可复现实验。</p>
          </div>
          <div v-if="draft.algorithm === 'quick_sort'" class="parameter-group">
            <span class="eyebrow">QUICK SORT PARAMETERS</span>
            <div class="field">
              <label for="pivot">枢轴策略</label
              ><select id="pivot" v-model="draft.pivotStrategy">
                <option value="first">首元素 first</option>
                <option value="random">随机 random</option>
              </select>
            </div>
            <div class="field">
              <label for="pivot-seed">枢轴随机种子</label
              ><input
                id="pivot-seed"
                v-model.number="draft.pivotSeed"
                type="number"
                step="1"
              />
            </div>
          </div>
          <label class="checkbox-field"
            ><input v-model="draft.visualization" type="checkbox" />开启排序动画
            <span>≤ 40 项</span></label
          >
          <p class="field-help">
            关闭动画可运行最多 2,000 项数据，仅展示指标与结果。
          </p>
        </fieldset>
        <p v-if="configError" class="notice error" role="alert">
          {{ configError }}
        </p>
        <div class="field">
          <label for="natural-text">用自然语言配置实验</label>
          <textarea id="natural-text" v-model="naturalText" maxlength="2000" />
          <button :disabled="busy || !naturalText.trim()" @click="parseText">
            {{ operation === "parse" ? "解析中…" : "解析配置" }}
          </button>
          <div v-if="pendingParse">
            <p>配置来源 {{ pendingParse.source }}</p>
            <pre>{{ JSON.stringify(pendingParse.config, null, 2) }}</pre>
            <button :disabled="busy || !pendingParse.session_id" @click="confirmParsed">
              确认解析配置
            </button>
            <button :disabled="busy" @click="pendingParse = null">取消</button>
          </div>
        </div>
        <div class="confirmation-note">
          <span>{{ dirty ? "①" : "✓" }}</span>
          <p>
            {{
              dirty
                ? "参数修改后需重新确认。确认配置不会执行排序。"
                : "后端已确认配置，可以开始运行。"
            }}
          </p>
        </div>
        <button
          class="secondary full"
          :disabled="busy || !dirty"
          @click="confirmConfig"
        >
          {{ operation === "confirm" ? "确认中…" : "确认配置" }}
        </button>
        <button
          class="primary full run-button"
          :disabled="busy || !!pendingParse || dirty || !session"
          @click="run"
        >
          {{ operation === "run" ? "运行中…" : "▶ 运行实验" }}
        </button>
        <details v-if="confirmed" class="confirmed-config">
          <summary>查看已确认配置</summary>
          <pre data-testid="confirmed-config">{{
            JSON.stringify(confirmed, null, 2)
          }}</pre>
        </details>
      </aside>
    </main>
    <footer class="page-footer">
      <span>AlgoVerse · 用实验理解算法</span
      ><span>真实执行轨迹 / 可复现参数 / 可回查结果</span>
    </footer>
  </div>
</template>
