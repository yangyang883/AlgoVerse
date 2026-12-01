# P0 科学评测报告（统一版本 real-20261201-183326）

> 负责人：组员 5（评测交付）。全部走真实后端，无模拟数据。结论受限项见 §6。

## 0. 执行摘要（分母严格区分环境阻塞）

| 指标 | 数值 | 分母与口径 |
|---|---|---|
| 题集总数 | 23 | `evaluation/datasets/v0.1/cases.seed.jsonl` |
| 环境阻塞题 | 9 | 缺 `QWEN_API_KEY`，`/parse` 返回 503 `MODEL_UNAVAILABLE`，**无法执行**，不计入产品失败分母 |
| 可执行题 | 14 | 总题 − 环境阻塞 = 23 − 9 |
| 执行成功率 | **92.86%** | PASS 13 / 可执行题 14 |
| 整体 PASS 率 | 56.52% | PASS 13 / 总 23（含环境阻塞，**仅作参考，不用于评估产品**） |
| 环境阻塞率 | 39.13% | 环境阻塞 9 / 总 23 |
| 验证通过率 | **5/5 = 100.00%** | 已产生后端 run 中 `validation.valid=true` 占比（共 5 个 run） |
| 生成式问答质量 | 未评 | `/chat` 为 BGE/FAISS 基础检索摘要，非 Qwen 生成式，`answer_points` 未人工双评 |

> **13 PASS / 9 BLOCKED / 1 FAIL 不能直接算成「准确率 13/23」**：9 条是环境阻塞（缺密钥），不是产品失败；正确口径是执行成功率 13/14 = 92.86%，环境阻塞单列。

## 1. 执行环境与版本冻结

| 项 | 值 |
|---|---|
| 题集版本 | v0.1 |
| 题集 sha256 | `7348ee3a55f28eb0d9e4b01a0cd5484842bf67e81e99beadc93b2e78ce6daa80` |
| 题集路径 | `datasets/v0.1/cases.seed.jsonl` |
| 后端仓库 HEAD | `7e8c657989a9` |
| 评测分支 | `eval/real-run-20261130` |
| 后端 base_url | `http://127.0.0.1:8000` |
| 运行模式 | real（真实 HTTP，is_mock=False） |
| run_uuid | `real-20261201-183326` |
| 后端 app commit（manifest 记录） | `7e8c657` |
| 开始/结束 | 2026-12-01T18:33:26+08:00 ~ 2026-12-01T18:33:42+08:00 |
| 复现命令 | `evaluation\scripts\run_eval.py --mode real --base-url http://127.0.0.1:8000` |
| 生成式模型 | 未启用（无 key，model_id=unset） |

两次独立运行（`real-d7-20261130-v4` 与本次 `real-20261201-183326`）逐题 verdict **无差异（可复现）**。

## 2. 逐题结果

| case_id | category | verdict | error_class | run_id(前缀) |
|---|---|---|---|---|
| CEX-0001 | counterexample | PASS | - | - |
| CEX-0002 | counterexample | PASS | - | - |
| CEX-0003 | counterexample | PASS | - | - |
| CEX-0004 | counterexample | PASS | - | 817bb5d5 |
| CFG-0001 | config_followup | BLOCKED | HTTP_503 | - |
| CFG-0002 | config_followup | BLOCKED | HTTP_503 | - |
| CFG-0003 | config_followup | BLOCKED | HTTP_503 | - |
| CFG-0004 | config_followup | BLOCKED | HTTP_503 | - |
| CFG-0005 | config_followup | BLOCKED | HTTP_503 | - |
| EXE-0001 | execution_explain | PASS | - | 68ffb734 |
| EXE-0002 | execution_explain | PASS | - | 89f2d600 |
| EXE-0003 | execution_explain | PASS | - | 408df343 |
| EXE-0004 | execution_explain | PASS | - | f944745a |
| EXE-0005 | execution_explain | FAIL | HTTP_422 | - |
| INV-0001 | invalid_input | BLOCKED | HTTP_503 | - |
| INV-0002 | invalid_input | BLOCKED | HTTP_503 | - |
| INV-0003 | invalid_input | BLOCKED | HTTP_503 | - |
| INV-0004 | invalid_input | BLOCKED | HTTP_503 | - |
| KNW-0001 | knowledge | PASS | - | - |
| KNW-0002 | knowledge | PASS | - | - |
| KNW-0003 | knowledge | PASS | - | - |
| KNW-0004 | knowledge | PASS | - | - |
| KNW-0005 | knowledge | PASS | - | - |

完整逐题（含 request_id / run_id / denominator / 备注）见 `evaluation/results/scorecard-20261201.csv`。

### 分类矩阵

| category | PASS | FAIL | BLOCKED | 合计 |
|---|---|---|---|---|
| config_followup | 0 | 0 | 5 | 5 |
| counterexample | 4 | 0 | 0 | 4 |
| execution_explain | 4 | 1 | 0 | 5 |
| invalid_input | 0 | 0 | 4 | 4 |
| knowledge | 5 | 0 | 0 | 5 |

## 3. 失败归因

### 3.1 唯一 FAIL：EXE-0005（产品口径冲突）

- **现象**：期望 `input.size=100` 且 `visualization.enabled=true` 时返回 `trace_truncated=true`（截断）；后端实际返回 **422 VALIDATION_ERROR**，`msg="visualization is limited to 40 items"`。
- **根因（定位到代码行）**：`backend/app/schemas/models.py:54-55`，Pydantic `model_validator(mode="after")` 在**请求解析阶段**就抛 `ValueError`，请求未进入执行层，因此不存在「截断 trace」的机会，也不会产生 `trace_truncated`。
- **题目口径自相矛盾**：`expected.notes` 写「应触发截断**或明确提示**」，但 `reference_metrics` 硬要求 `trace_truncated=true`，与后端「硬拒 + 明确提示」路径冲突。
- **request_id**：`15726c9d-f82f-4072-9a9a-96957356a814`
- **已开 issue**：[#18](https://github.com/yangyang883/AlgoVerse/issues/18)，等组员 2/3 裁决（A 改后端支持截断 / B 改题接受 422 明确提示）。

### 3.2 9 条 BLOCKED：全部依赖 `/parse`，缺 Qwen key

| 阻塞题 | 类别 | 直接依赖 | 错误 |
|---|---|---|---|
| CFG-0001 ~ CFG-0005（5 条） | config_followup | `POST /api/v1/experiments/parse` | 503 `MODEL_UNAVAILABLE` |
| INV-0001 ~ INV-0004（4 条） | invalid_input | `POST /api/v1/experiments/parse` | 503 `MODEL_UNAVAILABLE` |

根因：`backend/app/ai/provider.py` 的 `check_real_call()` 要求 `QWEN_BASE_URL / QWEN_MODEL / QWEN_API_KEY` 三项齐全；本机 `.env` 中 `QWEN_API_KEY` 为空（len=0）→ 抛 `NO_CREDENTIAL` → `/parse` 503。**环境阻塞，非产品缺陷**，不计入产品失败分母。

## 4. A/B/C/D 对照与消融

| 组 | 定义 | 本次是否执行 | 结果 |
|---|---|---|---|
| A | 原始 Qwen（无检索无解析） | 否 | 缺 key，全部 BLOCKED |
| B | Qwen + RAG | 否 | 缺 key，全部 BLOCKED |
| C | Qwen + RAG + 结构化解析 | 否 | 缺 key，`/parse` 503，全部 BLOCKED |
| D | 完整系统 | 是 | 13 PASS / 1 FAIL / 9 BLOCKED |

**对照与消融**：A/B/C 无真实数据，**无法做消融对比**。对照办法与评分维度已冻结在 `docs/evaluation-comparison-plan.md`（问答正确性 / 字段准确率 / 执行成功率 / 验证通过率），key 到位后按该文档执行。

## 5. 可核查证据

| 证据 | 路径 |
|---|---|
| 运行 manifest | `evaluation/results/raw/real-20261201-183326/manifest.json` |
| 逐题汇总（聚合统计） | `evaluation/results/raw/real-20261201-183326/summary.json` |
| 原始请求/响应（含 request_id） | `evaluation/results/raw/real-20261201-183326/responses.jsonl` |
| 失败详情（含 primary_code / evidence） | `evaluation/results/raw/real-20261201-183326/failures.jsonl` |
| 逐题评分表（含分母与归因） | `evaluation/results/scorecard-20261201.csv` |
| SQLite 回查（EXE 4 题，上一轮 run） | `evaluation/results/raw/real-d7-20261130-v4/sqlite_backcheck.json` |
| 复现命令 | `python evaluation/scripts/run_eval.py --mode real --base-url http://127.0.0.1:8000` |

> 所有 run_id / request_id 均来自真实后端响应，未伪造；可在 `responses.jsonl` 逐行回查。

## 6. 受限结论（必须显式说明）

1. **A/B/C 对照与消融无法进行**：缺 `QWEN_API_KEY`。不能得出「RAG 是否提升准确率」「结构化解析是否提升字段准确率」的结论。
2. **生成式问答质量未评**：KNW/CEX 的 PASS 仅代表「检索返回非空 + 格式合法」，`answer_points` 语义正确性未经人工双评；`/chat` 当前为 BGE/FAISS 基础检索摘要，非 Qwen 生成式 RAG。
3. **EXE-0005 结论未定**：取决于 issue #18 裁决；裁决前保持 FAIL。
4. **计时仅展示**：本机单进程，不跨机器、不用于性能评分。
5. **环境锁定**：结论在 `repo HEAD=7e8c657989a9`、本机无 key 条件下成立；key 到位或后端变更后需重跑。

## 7. 解锁项（下一步）

1. 填入 `QWEN_API_KEY`（`.env`，已 `.gitignore`，绝不提交）→ 重启后端 → 重跑 A/B/C/D，补全对照与消融。
2. issue #18 裁决 → 修复 EXE-0005 → 重跑该题。
3. KNW/CEX 生成式质量人工双评（key 到位后）。
