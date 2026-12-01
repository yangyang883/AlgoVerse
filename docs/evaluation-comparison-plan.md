# 评测对照与消融方案（D8–D10 配套，D10 主交付）

> 对应 `docs/guides/member-5-evaluation/d06-d10.md` D10：与组员 1/3 确定 A/B/C/D 同题同配置比较办法；评分表区分问答正确性、字段准确率、执行成功率与验证通过率。
>
> 负责人：组员 5（评测交付）。本文件为**办法与评分表**，真实跑数在 Qwen key 到位后补。

## 1. 四组系统定义

| 组 | 名称 | 组成 | 当前可执行状态 |
|---|---|---|---|
| **A** | 原始 Qwen | 直接调用 Qwen，无检索、无结构化解析 | **BLOCKED**（无 `QWEN_API_KEY`） |
| **B** | Qwen + RAG | Qwen 生成 + BGE/FAISS 检索增强 | **BLOCKED**（生成器不可用） |
| **C** | Qwen + RAG + 结构化解析 | 在 B 基础上加 `/parse` 结构化字段抽取 | **BLOCKED**（`/parse` 返回 503 `MODEL_UNAVAILABLE`） |
| **D** | 完整系统 | 前端 + 后端四排序 + 基础检索 + 多轮修订 + SQLite 回查 | **可跑**；问答仅基础检索摘要，生成式部分仍 BLOCKED |

## 2. 固定条件（保证可比，缺一不可）

| 项 | 固定方式 |
|---|---|
| 题集 | `evaluation/datasets/v0.1/cases.seed.jsonl`，锁定版本号，比较期间不增删题 |
| 输入 | 每题固定 request 快照存 `requests/`，四组使用**完全相同**的 body（仅 provider/管线不同） |
| 模型参数 | 模型 id、`temperature`、`max_tokens`、`top_p` 固定并写入证据 |
| 提示词版本 | `parse-vX.Y.Z` / `chat-vX.Y.Z`，改动即视为新基线，需重跑 |
| 知识版本 | 知识库 commit 或内容 hash，写入证据 |
| 运行环境 | 同一后端 commit、同一 Python/依赖版本、同一机器；`elapsed_ms` 不跨机器比较 |
| 失败样例 | 不得删除；失败与 BLOCKED 均计入分母或单列，按 §4 口径 |

## 3. 同题同配置规则

1. 每个 case 的请求体在四组间逐字节一致（除 `session_id` 等运行时字段）。
2. 涉及执行的题固定 `values` 或 `seed`，禁止把不同输入、不同计时环境混成「公平对照」。
3. 每组独立建会话，避免 `last_run_id` 跨组污染。
4. 记录每次请求的 `request_id`、每次执行的 `run_id`，作为可追溯锚点。

## 4. 评分维度与计算口径

| 维度 | 定义 | 计算方式 | 分母约定 |
|---|---|---|---|
| **问答正确性** | `expected.answer_points` 命中率 | 命中要点数 / 总要点数；人工双评取均值，分歧记录 | 全部问答类题（KNW/CEX/场景 C） |
| **字段准确率** | 解析/config 字段与金标准一致的比例 | 正确字段数 / 总字段数（`algorithm`、`input`、`parameters` 等逐一比对） | 结构化解析类题（CFG/INV/场景 B） |
| **执行成功率** | `/run` 返回 200 且 `validation.valid=true` | 成功题 / 可执行题 | **可执行题**（排除环境阻塞题） |
| **验证通过率** | 已执行题中 `validation.valid=true` 的占比 | 通过数 / 已执行数 | 已执行题 |

> 环境阻塞（如无 Qwen key 的 503）单列 **BLOCKED**，不计入 FAIL，也不进执行成功率分母；必须在报告中显式给出阻塞题数与原因。

## 5. 评分表模板

运行结果表（每行一题 × 一组）：

| group | case_id | 类别 | 问答正确性 | 字段准确率 | 执行成功 | 验证通过 | request_id | run_id | 状态 |
|---|---|---|---|---|---|---|---|---|---|
| A | KNW-0001 | knowledge | 待评 | — | — | — | — | — | BLOCKED |
| C | CFG-0001 | config | 待评 | 待评 | — | — | — | — | BLOCKED |
| D | EXE-0001 | execution | — | — | 1 | 1 | `见证据` | `见证据` | PASS |

汇总表（每行一组）：

| group | 题数 | 问答正确性 | 字段准确率 | 执行成功率 | 验证通过率 | BLOCKED | FAIL |
|---|---|---|---|---|---|---|---|
| A | 23 | 待填 | 待填 | — | — | 待填 | 待填 |
| B | 23 | 待填 | 待填 | — | — | 待填 | 待填 |
| C | 23 | 待填 | 待填 | — | — | 待填 | 待填 |
| D | 23 | 基础检索可评/生成式 BLOCKED | 待填 | 见 `real-d7-20261130-v4` | 4/4 | 9 | 1 |

## 6. 当前可执行状态（2026-11-30）

- **A/B/C**：无 `QWEN_API_KEY`，`/api/v1/experiments/parse` 返回 503 `MODEL_UNAVAILABLE`，相关题记 BLOCKED。
- **D**：后端 `real-d7-20261130-v4` 已跑 23 题，PASS 13 / BLOCKED 9 / FAIL 1；EXE 4 题 `validation.valid=true` 且 SQLite/GET 双回查一致。
- **已知产品口径问题**：EXE-0005 期望 `trace_truncated=true`，后端实际 422（`visualization is limited to 40 items`），见 issue #18。

## 7. 需与组员 1/3 确认的事项

1. **A 组提示词**：是否允许系统提示（如"只回答算法问题"），还是纯裸 prompt。
2. **温度/max_tokens 固定值**：建议 `temperature=0`、`max_tokens` 按题型统一。
3. **字段金标准**：CFG/INV 的期望 config 字段由谁标注、是否双人复核。
4. **知识版本锚点**：RAG 组需给出知识库 commit/hash，写进每组证据头。
5. **计时口径**：是否只比单次端到端延迟，`elapsed_ms` 是否纳入评分（建议仅展示不分胜负）。

## 8. 执行计划（Qwen key 到位后）

1. 冻结题集与提示词版本，写入 `evaluation/manifest.json`。
2. 依次跑 A → B → C → D，每组独立会话与证据目录 `evaluation/results/compare/<group>/`。
3. 自动项（执行成功率、验证通过率、字段准确率）由脚本产出；问答正确性走人工双评。
4. 汇总 §5 两张表，附每组 `request_id/run_id`，输出对照报告。
5. 消融：以 D 为全量，逐个移除 RAG（→A）、移除结构化解析（→B），记录各维度差值。
