# D3 Qwen → 冒泡排序联调证据（更新至 2026-11-27）

## 结论

**D3 真实 Qwen HTTP 闭环：PASS（2026-11-27 独立复验）。** 当前工作区的 `127.0.0.1:8001` 服务完成真实 `/parse → /run → GET`，三段均返回 HTTP 200；`source=qwen`、冒泡排序结果 `[1,2,3]`、验证、指标、轨迹及 SQLite 回查均有脱敏证据。早期 BLOCKED 记录保留为排障历史。未推送、未合并 PR #6/#12 或 main。

最终验收复查（2026-11-26，`codex/d3-qwen-integration` @ `3d339c0`）：进程环境及 Provider 的 `.env` 加载结果均显示 `QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_API_KEY` 为 **MISSING**。本轮未启动真实服务，也未发起三段 HTTP；没有新的真实 `request_id`、`run_id` 或 SQLite 回查结果。GitHub 上的源码和脱敏样例不包含可供本机调用的私有凭据，因此不以组员 1 的样例代替本机验收。

后续配置进度（2026-11-26）：按组员 1 的已核验证据，在隔离 worktree 根目录的 Git 忽略 `.env` 中设置了 `QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1`、`QWEN_MODEL=qwen-flash`、超时 30 秒和温度 0。Provider 读取检查显示地址与模型已设置，`QWEN_API_KEY` 仍为 **MISSING**；因此真实三段 HTTP 仍未执行，D3 状态不变。

## 代码与调用入口

- 组员 1 PR #6 初次检查的提交：`ed0a03ac747afacdcf143649d172551162236f1f`；2026-11-26 更新后头提交：`54a4491206ccf043f14af816eb2840d5c073a8a0`。本地复制了经 Git blob SHA 核对的 Provider、Planner、提示词和错误类型。集成工作区：`AlgoVerse-d3-qwen-integration`，分支 `codex/d3-qwen-integration`；适配代码提交：`057a3d8`。
- 真实 Provider：`QwenProvider().chat_json(messages, source="qwen", request_id=...)`，请求为 OpenAI 兼容 `POST {QWEN_BASE_URL}/chat/completions`，模型为环境变量 `QWEN_MODEL`，温度默认 0，超时默认 30 秒。环境变量还包括 `QWEN_API_KEY`、`QWEN_TIMEOUT`、`QWEN_TEMPERATURE`；Provider 可从未入 Git 的 `.env` 加载。
- Planner：`parse(text: str, *, source="qwen", session=None, provider=None, tool_fn=None, request_id=None, max_repair=1) -> ParseOutcome`。提示词版本 `parse-v1.1.0`；组员 1 上游实测模型为 `qwen-flash`，本机 `QWEN_MODEL` 仍未配置。`ParseOutcome` 有 `status`、`config`、`source`、工具建议、澄清文本、错误码、修复信息、提示词版本。仅 `status=ok` 且配置存在时转换为 `ParseResult`。
- 原路由只接受 `provider(body) -> ParseResult`，不懂 `ParseOutcome` 的澄清态和错误态。组员 3 在 `services/ai_parse.py` 做状态及错误码映射；不实现第二套模型调用。默认路径每次请求按环境变量创建和关闭 Provider，成功结果仍由路由显式 `ParseResult.model_validate()`。已有会话仅向 Planner 传后端保存的配置切片，最后仍通过 `accept_parse` 对 `confirmed_changes` 做白名单和 Pydantic 校验。模型不能执行算法或覆盖未确认字段。
- PR #6 另交付 `ai/integration.py`，可用 `make_parse_provider()` 注入 `app.state.parse_provider`；该封装另生请求 ID、未传后端会话切片。组员 3 采用薄适配，保留统一 `request_id` 和会话安全规则。工具建议本期不暴露，`/chat` 暂不接 RAG；公开错误码使用后端的 `MODEL_UNAVAILABLE` / `MODEL_TIMEOUT` / `VALIDATION_ERROR` / `CONTEXT_CONFLICT`，原始 AI 错误类型以同一 request_id 记入内部日志。这三项为本轮集成决策，未来改变时再更新公共契约。

## 固定响应证据（Mock，隔离测试 SQLite）

输入：`请用冒泡排序把3、1、2从小到大排序`。固定 Planner 输出 `ExperimentConfig(input.values=[3,1,2])`，`source=mock`。

| HTTP 步骤 | 实测 |
|---|---|
| `POST /api/v1/experiments/parse` | 200；`request_id=18ef25e0-c6be-45c8-8a8d-45233807edf0`；`source=mock`；需确认 |
| `POST /api/v1/experiments/run` | 200；使用上一步确认配置和 `X-Session-ID`；`run_id=3e02d923-fe45-4d91-ba39-38e982639690`；输入 `[3,1,2]`；输出 `[1,2,3]`；`validation.valid=true`；seed 默认 42，比较指标与 trace 存在 |
| `GET /api/v1/experiments/{run_id}` | 200；从 SQLite 读取的结果与运行响应完全一致 |

真实 localhost 隔离服务运行在 127.0.0.1:8001，使用独立临时 SQLite。真实 Qwen 请求同一自然语言，响应为 HTTP 503、`MODEL_UNAVAILABLE`，`request_id=1fc4ea04-18ff-46bd-9fdb-421583a79d9d` 与响应头一致，`data=null`，未暴露密钥。因凭据缺失，**没有**真实模型解析响应、真实模型 run_id 或真实模型查询证据。

组员 1 更新的 PR #6 中，`backend/artifacts/integration-smoke.json` 记录了 `qwen-flash` 的一次真实调用，解析数组 `[3,1,2]`，其服务内执行结果为 `[1,2,3]`。这是**上游 Provider 证据**，不是本机 `/parse → /run → GET` 的 HTTP 抓包。组员 5 的 D3 runbook 若仍写 `qwen-plus`，应按此实际模型改为 `qwen-flash`；PR #6 交接文档第 110 行测试名应为 `test_ai_integration.py`，`test_integration.py` 是组员 3 原有 HTTP 测试。

## 异常、契约与质量检查

- HTTP 测试覆盖固定响应链路、缺凭据、超时、网络错误、非法 JSON、Schema 错误、不支持算法和未知字段的错误码；原有会话测试覆盖局部修订、无上下文、非法配置、request_id。完整后端 `python -m pytest -q`：**48 passed**（包括组员 1 更新 PR #6 的本地只读测试文件）。
- 更新后的 PR #6 `backend/tests/test_ai_integration.py` 与组员 3 `test_d3_ai_integration.py` 合跑：**12 passed**；该上游文件只用于兼容验证，未纳入组员 3 提交。
- `python scripts/export_contracts.py --check`：通过；本轮未修改公共 Schema 或生成类型。
- 组员 3 修改文件 Ruff：通过。全后端 Ruff：**46 项失败**，均在本轮复制的组员 1 原始 Provider/Planner/错误文件（主要是 Python 类型注解规则）；如把只读检查的 RAG 和 `integration.py` 也纳入工作区扫描，则共 **64 项**。未改写组员 1 的源码来掩盖问题。
- 独立 worktree 初次前端 typecheck 因未安装依赖失败；执行 `npm ci --no-audit --no-fund` 后，`npm run typecheck` 和 `npm run build` 均通过。
- 测试使用正常 Windows 进程；此前受限进程的异步 pytest 曾卡住，本轮未把受限进程结果当作通过。

## D5 RAG 与组员 2 预检查

- PR #6 的 `rag.py` 已只读核对：`load_index(index_path, use_real_bge=False) -> Index`，`Index.search(query, top_k=4) -> RagAnswer`；BGE 默认 `BAAI/bge-small-zh-v1.5`，FAISS 索引含 `knowledge_version`，来源包含 `source_id`、`title`、`version`，知识版本声明 `kb-v1.0.0`。离线哈希检索明确不同于真实 BGE；本轮不接 `/chat`，也不把检索命中当答案准确。
- PR #12 注册名为 `bubble_sort`、`insertion_sort`、`quick_sort`、`merge_sort`。其注册表暂将后三种标为 `executable=false`，以免现有 HTTP 服务误报已接通；快速排序增加 `pivot_strategy`（随机策略还涉及 seed）。PR #12 的 `TraceRecorder.to_trace_models()` 输出当前 Pydantic `TraceEvent`。后三种算法的 HTTP 调度、公共 Schema 参数扩展归组员 3 后续集成；执行器正确性和参数契约归组员 2。本轮未合并 PR #12。

## 下一步与阻断

1. 在安全的本机配置渠道提供真实 Qwen 地址、型号和凭据后，重新启动隔离服务，按同一输入依次实测真实 `/parse → /run → run_id 查询`，保存脱敏响应及模型版本。无需在群里明文发送密钥。
2. 组员 1 确认会话切片、`ai/integration.py` 与组员 3 适配入口的统一方式，并修正 PR #6 原始 AI 文件的 Ruff 问题；知识来源由组员 5 独立核验。
3. 组员 2 确认快速排序参数取值及执行器测试；四排序 HTTP 接入属于后续 D7，不计入本次 D3。

截至 2026-11-26，仅有本地集成提交，**当时的 D3 不可标记 PASS**。

## Windows 一键真实联调工具（2026-11-27）

仓库根目录执行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\start-qwen-integration.ps1`，只需在隐藏输入提示中输入一次 API Key。脚本在当前进程设置已确认的北京地域地址和 `qwen-flash`，不写入 `.env`、命令行参数或证据；先调用真实 Planner 做 smoke，再启动独立临时端口的 FastAPI，执行 `/parse → /run → run_id 查询`。成功后追加本文件的真实验收段落，并将脱敏 JSON 保存到 `docs/d3-evidence/qwen-http-<UTC时间>.json`；失败时不写 PASS。FastAPI 子进程总在结束时停止。

此 worktree 未包含 PR #6 的 `backend/scripts/provider_smoke.py`，故入口直接复用已集成的 `app.ai.planner.parse(source="qwen")`，没有第二套模型客户端。真实调用失败时仅将分类写入 `docs/d3-evidence/qwen-http-failed-<UTC时间>.json`，不保存 Provider 原文。无密钥验证：PowerShell 语法 0 错；空 SecureString 返回 BLOCKED、退出码 2；`-SelfTest` 实测启动/健康检查/仅清理本次服务；成功与失败证据脱敏、无密钥拒绝均有 pytest 覆盖。完整后端 pytest **51 passed**，契约 `--check` 及新增文件 Ruff 通过。真实三段 HTTP 尚待用户在本机输入有效 Key，当前 D3 仍为 **BLOCKED**。

## 2026-11-27 真实调用复查

- Windows PowerShell 5.1 原先无法解析无 BOM 的中文脚本，已修复编码；隐藏输入提示与空输入退出均实测。脚本只在当前进程保存输入的密钥，退出时清除。用户先前在普通 PowerShell 提示符输入过密钥，应撤销该密钥；联调使用新密钥。
- 第一次真实 Provider Smoke 的脱敏证据为 `docs/d3-evidence/qwen-http-failed-20261127T024229Z.json`，旧脚本仅记录 `NETWORK_OR_PERMISSION`，无法进一步归因。修订后的脚本只按 HTTP 状态码或连接错误给出固定类别，不记录响应正文或密钥。
- 受限工具环境下，未携带密钥的 DNS 检查无法解析 `dashscope.aliyuncs.com`；该环境启动的真实 Smoke 记录 `NETWORK`，证据为 `docs/d3-evidence/qwen-http-failed-20261127T025226Z.json`。正常 Windows 网络环境中，未携带密钥的接口探测返回预期 HTTP 401，证明端点可达；同一环境重新执行真实 Smoke 后得到 `AUTH_401`，证据为 `docs/d3-evidence/qwen-http-failed-20261127T025415Z.json`。该结果表明请求到达百炼，但鉴权未通过；没有成功的模型解析、真实 `/parse`、`/run` 或 SQLite 回查结果。用户确认输入的密钥来源为北京地域按量付费空间，仍需核对密钥有效性、所属空间及粘贴内容；脚本现会去除粘贴时的首尾空白。
- 用户核对密钥来源后，在正常 Windows 网络环境第二次运行脚本，真实 Smoke 仍为 `AUTH_401`；脱敏证据为 `docs/d3-evidence/qwen-http-failed-20261127T030025Z.json`。该次也没有进入 FastAPI 三段 HTTP。未读取、记录或展示密钥；下一步需要用户在北京地域 API Key 页面检查密钥状态，必要时重新创建并复制完整密钥，且只在脚本隐藏提示中输入。
- 正常 Windows 环境 `python -m pytest -q`：**52 passed**。`python backend/scripts/run_d3_integration.py --self-test`：**PASS**，隔离 FastAPI 启动、健康检查与进程清理通过。`python scripts/export_contracts.py --check`：**PASS**。`python -m ruff check backend`：**FAIL，64 项**，均位于本工作区未改写的组员 1 AI 源文件；本轮修改的 runner 与测试文件 Ruff 通过。受限环境完整 pytest 在 10 项后卡住，已停止，不记作通过。
- 截至本节所述的一键脚本复查，真实 HTTP 验收仍为 BLOCKED；后续独立复验结果见下节。

## 2026-11-27 最终独立 HTTP 与 SQLite 核验

用户报告在 `127.0.0.1:8001` 完成三段 HTTP，给出 `run_id=fc9660fc-06b5-4ea6-8693-a3c4e45ec734`。组员 3 从当前工作区 `backend/algoverse.db` 的 `experiments` 表只读取得该行，并通过同一服务的 GET 回查取得 HTTP 200。SQLite 行的完整字段及 HTTP 回查证据见 `docs/d3-evidence/d3-real-http-20261127-run-bfb6912f.json`。原 run 的输入 `[3,1,2]`、输出 `[1,2,3]`、`validation.valid=true`、3 次比较、2 次交换、7 条真实 TraceEvent、`trace_truncated=false`、seed 42、`status=completed`；创建时间为 `2026-11-27T07:17:15.786229Z`。原 run 的 `/parse` 和 `/run` 原始响应、request_id 未留档，数据库也不保存 `source`，因此这部分只按用户报告记录，不伪称已独立验证。

为补齐可复查的真实链路，在同一运行中的服务另行执行一次相同输入，三段均实测 HTTP 200：

| 步骤 | 独立实测证据 |
|---|---|
| `POST /api/v1/experiments/parse` | `source=qwen`；模型 `qwen-flash`；提示词 `parse-v1.1.0`；`request_id=3c3d069f-fb79-4cbc-ae16-90107d166f6e`；配置为 `bubble_sort`、`values=[3,1,2]`、seed 42；后端生成 session_id |
| `POST /api/v1/experiments/run` | 使用上一步返回的完整配置及 `X-Session-ID`；`run_id=bfb6912f-c5d7-471a-826f-1a5ad923b5aa`；`request_id=0014a261-85ca-4682-90fc-46c6097b728c`；输出 `[1,2,3]`；`validation.valid=true`；3 次比较、2 次交换、7 条 TraceEvent |
| `GET /api/v1/experiments/{run_id}` | HTTP 200；回查的整个 `data` 对象与 `/run` 响应完全一致；SQLite 行中的配置、输入、输出、指标、验证、轨迹逐项与 `/run` 响应一致 |

新 run 的 SQLite 创建时间为 `2026-11-27T07:23:57.577590Z`，`trace_truncated=false`。模型 `qwen-flash` 来自用户报告及一键脚本配置，提示词版本 `parse-v1.1.0` 来自当前源码；两者未出现在本次 HTTP 响应或 SQLite 行中，不能作为服务进程内部版本的独立证明。当前 checkout 在核验时的 HEAD 为 `83c03db`；运行中的服务进程具体加载哪一提交也无法单凭 HTTP 证明。完整脱敏 JSON 证据包含两条 SQLite 完整记录、三段 HTTP 请求响应、各 request_id 与逐项比对结果，不含 `.env`、API Key 或 Authorization Header。**D3 的真实 Qwen → 冒泡排序 → SQLite HTTP 闭环可标记 PASS**；全后端 Ruff 的组员 1 文件问题仍是独立质量检查阻断，不在此处虚报为通过。

## 2026-11-28 PR #6 最新源码本地集成预览

在独立 worktree 以组员 1 PR #6 头提交 `6cc1a05` 为基础，只应用组员 3 的八个 D3 文件；未复制旧版 AI 源码，也未改动 main。正常 Windows 环境的 `python -m pytest -q` 为 **84 passed**（另有 2 条 faiss 依赖弃用警告），`python scripts/export_contracts.py --check` 通过，`python -m ruff check backend` 全绿。`python backend/scripts/run_d3_integration.py --self-test` 的隔离 FastAPI 启动、健康检查及进程清理通过。旧集成工作区的真实 HTTP 证据保留；新组合另行完成真实三段 HTTP，见下节。PR #6 尚未合入 main，因此此预览分支只在本地准备。

## 真实 HTTP 验收 2026-11-28T08:37:35.562407+00:00

PASS；模型 qwen-flash；提示词 parse-v1.1.0；提交 6cc1a05；seed=42；parse/run/get request_id=59aa3a37-b1fb-4f3b-a4df-183e1b95d350/679020e4-e786-461b-86c7-8295bfd0d4bc/294e5bfa-fd57-47c0-a3a1-27acfc1a7c42；run_id=c4e49931-d91a-4e0e-9509-433038314e3b；输出 [1,2,3]；SQLite 回查一致。脱敏证据：`docs/d3-evidence/qwen-http-20261128T083735Z.json`。

证据中的 `git_commit=6cc1a05` 是运行时 worktree 的基础 HEAD；该次运行同时包含尚未提交的组员 3 D3 补丁，因此不能把它理解为未修改的组员 1 提交单独通过联调。真实 `/parse`、`/run`、GET 由同一脚本启动的隔离 FastAPI 完成，三段 request_id 各自可追踪；`source=qwen`、输入 `[3,1,2]`、输出 `[1,2,3]`、`validation.valid=true`、3 次比较、2 次交换、7 条 TraceEvent 及完整结果回查一致均已从脱敏 JSON 核对。


## D3 验收记录归档索引（2026-11-30 由组员 5 核对）

本节只整理既有证据，不新增验收结论，也不把 D3 结果计入 D7 或 main。

| 项 | 值 |
|---|---|
| 验收分支 | `codex/d3-qwen-integration`（D3 预览集成 worktree，基于组员 1 PR #6 头提交） |
| 基础提交 | `6cc1a05`（worktree 基础 HEAD，另含组员 3 尚未提交的 D3 适配补丁） |
| 验收环境 | D3 预览集成 worktree，脚本启动的隔离 FastAPI，独立临时 SQLite |
| 输入 → 输出 | `[3, 1, 2]` → `[1, 2, 3]` |
| run_id | `c4e49931-d91a-4e0e-9509-433038314e3b` |
| parse request_id | `59aa3a37-b1fb-4f3b-a4df-183e1b95d350` |
| run request_id | `679020e4-e786-461b-86c7-8295bfd0d4bc` |
| get request_id | `294e5bfa-fd57-47c0-a3a1-27acfc1a7c42` |
| 模型 / 提示词 | `qwen-flash` / `parse-v1.1.0` |
| 指标 | comparisons=3，swaps=2，trace_truncated=false |
| validation | `valid=true`，`reason=null` |
| SQLite 回查 | `GET /api/v1/experiments/{run_id}` 返回与 SQLite 行逐项一致 |
| 证据文件 | `docs/d3-evidence/qwen-http-20261128T083735Z.json` |
| 验收时间 | 2026-11-28T08:37:35Z |

**口径限制**：本记录属于 D3 预览集成分支的历史验收，不能作为最新 main 或 `codex/d7-integration-preview` 的 Qwen 复验结果。D7 当前分支在无 `QWEN_API_KEY` 时 `/api/v1/experiments/parse` 仍返回 503 `MODEL_UNAVAILABLE`，评测侧对应 CFG/INV 共 9 题记为 BLOCKED，详见 `evaluation/results/raw/real-d7-20261130-v4/REPORT.md`。
