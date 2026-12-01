# 组员1 AI/NLP D06–D10 交接

分支：`feature/ai-nlp-d06-d10`（基于 `origin/main` 的 PR #6 合并提交 `9a24340`）。

## 0. 边界与当前依赖

- 本次只新增/修改 `backend/app/ai/` 与 `backend/tests/`，以及本文档；未改 `app/main.py`、`app/services/`、`app/schemas/`、数据库或前端。
- 基线 `main` 中 `/api/v1/chat` 仍是 501，`ExperimentConfig.algorithm` 仍只放开 `bubble_sort`；四排序 HTTP 在 PR #12，D7 前端联调在 PR #13，均尚未合入 `main`。
- 因此 D06–D10 交付的是**AI 侧可注入能力 + 离线验收**；实际路由、会话状态流转、工具预算与执行仍由组员3在服务层完成，不能把本模块的建议直接当作执行授权。

## 1. 代码入口

| 日 | 模块 | 入口 | 交付 |
|---|---|---|---|
| D06 | `app/ai/chat.py` | `make_chat_provider(index)`、`from_rag_answer()`、`failure_answer()`、`mark_model_failure()` | Top-k 收敛 3–5、source_id 去重、正文 `[source_id]` 引用、检索无结果/模型失败分类 |
| D07 | `app/ai/session.py` | `suggest_revision()`、`FOLLOW_UP_EXAMPLES` | 仅输出用户明示字段的 `changes`，缺上下文/过期请求澄清，保留 `old_run_id` |
| D08 | `app/ai/tools.py` | `route_intent()`、`validate_suggestions()`、`TOOL_WHITELIST` | 意图路由 + 工具建议强校验；未知工具/额外参数直接拒绝 |
| D09 | `app/ai/policy.py` | `current_policy()`、`as_dict()` | 超时与“最多一次修复”的单一元数据来源；预算只作服务层建议 |
| D10 | `app/ai/explanation.py` | `build_explanation()`、`Explanation.to_report()` | 只用执行器字段生成解释，标注不确定性与计时环境 |

`planner.py` 的工具白名单校验已改为引用 `tools.validate_suggestions()`；`integration.py` 的 `max_repair` 默认值改为引用 `policy.MAX_SCHEMA_REPAIRS`。两处均为单一来源收敛，不改变 D03 的 HTTP 契约。

## 2. D06：带来源的 ChatResult 样例

```json
{
  "session_id": "由组员3会话服务生成",
  "answer": "根据检索到的 2 条可核查知识条目：\n[SORT-004] 排序算法稳定性：...\n[SORT-008] 插入排序：...",
  "sources": ["SORT-004", "SORT-008"],
  "state": "由组员3的 ConversationState 原样填入"
}
```

- `source_ids` 来自真实 FAISS 检索结果，去重键为 `source_id`，同 ID 保留最高分。
- `failure_kind`：`none` / `retrieval_empty` / `index_missing` / `embedding_unavailable` / `rag_unavailable` / `model_unavailable`。
- 检索无结果时 `sources=[]`、`answer=未检索到可核查的知识条目。`，不写假来源；模型失败时保留真实来源但改写答案，不把检索摘要冒充模型生成。
- 检索元数据（交接组员5）：`embedding`（`BAAI/bge-small-zh-v1.5` 或 `offline-hash`）、`knowledge_version=kb-v1.0.0`、`top_k=4`。

## 3. D07：多轮局部修订样例

```json
{
  "text": "再把规模改成 30",
  "changes": {"input.size": 30},
  "modified_fields": ["input.size"],
  "needs_clarification": false,
  "old_run_id": "run-1",
  "comparison_hint": "输入条件变化，只能建议“条件变化对比”，不能作为同输入公平对照。"
}
```

- 只把明示字段交给 `/parse` 的 `confirmed_changes`；`distribution/seed/values` 等字段继承，不出现在 `changes`。
- 缺 `last_config`、会话过期、未识别字段时返回 `needs_clarification=true`，不猜测。
- D3/D7 的真实 Qwen HTTP 复验证据仍在 `backend/artifacts/http-e2e-recheck.json`（PR #6 head `4267a08`），本模块不重复造会话状态。

## 4. D08：工具白名单

`search_knowledge` / `get_algorithm_capability` / `generate_dataset` / `run_registered_algorithm` / `validate_result` / `compare_runs` / `summarize_experiment`。

- 路由示例：知识问答 → `search_knowledge`；“用冒泡排序跑一下” → `run_registered_algorithm(algorithm=bubble_sort)`；未指明算法 → 请求澄清。
- 未知工具 → `E-UNKNOWN-TOOL`；额外参数/越权键 → `E-TOOL-ARGS-INVALID`。
- 本模块**不执行**任何工具。最终白名单校验、状态流转和实际调用入口仍归组员3。

## 5. D09：请求策略与错误口径

```json
{
  "timeout_seconds": 30.0,
  "max_schema_repairs": 1,
  "model_call_budget": 2,
  "tool_call_budget_suggestion": 4
}
```

- `timeout_seconds` 可由 `QWEN_TIMEOUT` 覆盖，由 `QwenProvider` 的 `httpx.Timeout` 执行。
- Schema 非法最多一次修复，原始错误类别写入 `repair.reason`；调用次数与工具预算仅是交给组员3的建议值，AI 侧没有第二套调度器。
- HTTP 映射沿用已确认契约：`needs_clarification → 409 CONTEXT_CONFLICT`；超时 `504 MODEL_TIMEOUT`；不可用 `503 MODEL_UNAVAILABLE`；校验/Schema/非法 JSON/不支持算法 `422 VALIDATION_ERROR`；`details` 不虚构 `loc`。

## 6. D10：有证据的解释样例

```text
run_id=run-d10 使用 bubble_sort 处理 3 项输入。
执行器输出：[1、2、3] 共 3 项。
执行器上报指标：comparisons=3.0、swaps=2.0、elapsed_ms=0.01。
结果校验：valid=True。
不确定性：指标只引用执行器上报字段，未由模型推断比较次数或耗时；elapsed_ms 仅计本机 perf_counter 的核心排序循环，环境变化时不作横向基准。
计时环境：python=3.11.x、platform=Windows、machine=AMD64、perf_counter_monotonic=True、perf_counter_resolution=...
```

- `evidence_fields` 固定为 `run_id / config.algorithm / input / output / metrics / validation / trace_truncated`。
- 指标缺失时不补数；轨迹截断时显式提示；不把本机计时当跨平台基准。

## 7. 模型与版本元数据（交接组员5）

- 模型：`qwen-flash`；temperature：`0`；Provider 版本：`1.0.0`。
- 解析提示词版本：`parse-v1.1.0`；知识版本：`kb-v1.0.0`；检索 Top-k：`4`。
- 失败分类：`E-QWEN-*` / `E-SCHEMA-*` / `E-AMBIGUOUS-INPUT` / `E-UNKNOWN-TOOL` / `E-TOOL-ARGS-INVALID` / `E-RAG-*`；内部日志用 `request_id` 追踪。

## 8. 验收命令

```bash
cd backend
python -m pytest -q tests/test_d06_d10.py
python -m ruff check backend
python -m pytest -q
python scripts/export_contracts.py --check
```

## 9. 与组员3接口的真实闭环（2026-12-01）

已在同步后的 `main@9481f0a` 上完成 AI 侧能力到 HTTP 接口的接线：

- `/api/v1/experiments/parse`：真实 `qwen-flash` 解析；`ParseResult.tool_suggestions` 暴露白名单内的建议。
- `/api/v1/chat`：先走 RAG，再用 D06 `from_rag_answer()` 做 Top-k 收敛、来源去重和 `[source_id]` 引用；不再直接返回原始 `RagAnswer.answer`。
- `/api/v1/experiments/{run_id}/report`：用 D10 `build_explanation()` 基于真实 `ExperimentResult` 生成解释；不再 501。
- 工具建议不构成执行授权：模型输出中的未授权建议在进入 Planner 前逐条过滤并记录；任何注入 provider 给出的未授权建议也会被 `ParseResult` 校验拦截为 422。实际执行仍只经过 `/api/v1/experiments/run` 的后端校验。

真实 HTTP 闭环命令（`backend/` 下，需先配置 `QWEN_*`）：

```bash
python scripts/verify_ai_closed_loop.py
```

本次留证：

- `backend/artifacts/ai-closed-loop-evidence.json`：20/20 断言通过，含 health → parse → run → chat → report → 旧 run / 会话追溯的脱敏请求响应。
- `backend/artifacts/ai-closed-loop-transcript.jsonl`：Qwen 调用元数据，无正文、无密钥。
- 真实模型：`qwen-flash`；提示词：`parse-v1.1.0`；知识版本：`kb-v1.0.0`。
- BGE 使用本机已缓存模型离线加载，避免 HuggingFace 联网 HEAD 失败；RAG 实现本身未改。
