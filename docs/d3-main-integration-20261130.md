# D3 接线主线移植验收（2026-11-30）

## 基线与范围

从 `origin/main` `9a24340f93a794f303b44be0c86ea2fc92bf73e9`（PR #6 合并提交）建立 `codex/d3-main-integration-20261130` 独立 worktree。原 D7 验收快照 `488a4ac` 保持不变。本分支只移植组员 3 的 D3 提交 `4f78fe8`，另加公开错误封套回归；没有移植 PR #12 的排序实现、D7 后端或前端代码。主线已有的 `bubble_sort` 用于 D3 冒泡闭环。

拟提交文件：

- `backend/app/main.py`：在现有 `/parse` 路由调用薄适配层；保留后端 `request_id`、`ParseResult.model_validate()`、会话确认规则及统一错误封套。
- `backend/app/services/ai_parse.py`：将组员 1 Planner 的成功结果转为现有契约，将失败映射至后端公开错误码；内部 `E-*` 仅记入服务端日志。
- `backend/tests/test_d3_ai_integration.py`、`backend/tests/test_d3_runner.py`：固定 Provider 替身的 HTTP 闭环、错误封套及脚本安全回归。替身结果不计作真实 Qwen。
- `backend/scripts/run_d3_integration.py`、`start-qwen-integration.ps1`：真实 Provider smoke、本地服务、三段 HTTP、脱敏归档及本次进程清理。
- `docs/d3-qwen-bubble-integration.md` 和 `docs/d3-evidence/` 两份 JSON：既有 D3 历史脱敏验收证据，日期为 2026-11-27/28；**不是**这次主线移植后的真实 Qwen 复验。
- 本文件：本次组合的独立测试记录和待办。

组员 1 的 `provider.py`、`planner.py`、`errors.py`、`prompts.py` 沿用已合入主线的版本，未复制或修改。`backend/pyproject.toml` 已把 `httpx` 放在正式运行依赖；`write_transcript()` 只保存元数据，敏感正文测试仍在主线。

## 本次实际结果

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `python -m pytest -q`（`backend`） | **PASS：89 passed，2 条 FAISS 依赖弃用警告** | 2026-11-30 正常 Windows 终端实际执行 |
| `python -m ruff check backend` | **PASS** | All checks passed |
| `python scripts/export_contracts.py --check` | **PASS** | 返回码 0，契约未改动 |
| `python scripts/run_d3_integration.py --check` | **PASS** | Provider、FastAPI、路由预检完成 |
| `python scripts/run_d3_integration.py --self-test` | **PASS** | 无密钥启动 localhost FastAPI、健康检查并仅清理本次进程 |
| 固定响应 `/parse → /run → SQLite GET` | **MOCK PASS** | `test_d3_ai_integration.py`，真实 FastAPI 应用、冒泡执行和 SQLite 回查；解析来源明确为 `mock` |
| 409/422/503/504 与 `request_id` | **MOCK PASS** | 4 组故障注入 HTTP 回归：公开 `error.code` 为 `CONTEXT_CONFLICT`、`VALIDATION_ERROR`、`MODEL_UNAVAILABLE`、`MODEL_TIMEOUT`；响应体 ID 与 `X-Request-ID` 相同，不泄漏内部 `E-*`、模型正文或模型侧请求 ID |
| 真实 Qwen `/parse → 确认 → /run → GET` | **BLOCKED** | 本次进程无 `QWEN_API_KEY`、`QWEN_BASE_URL`、`QWEN_MODEL`；未发起真实模型调用，不复用旧证据冒充新结果 |

本次只验证了主线 PR #6 + D3 薄适配。`488a4ac` 的 187 项后端与 10 项浏览器测试属于 D7 **预览组合**，不能当作这条 D3 主线分支的测试数。

## 安全与下一步

拟提交差异中没有 `.env`、SQLite 文件、密钥值、Authorization Header 或本机个人绝对路径。脚本从隐藏提示接收 Key，只把 Key 注入本次进程并在结束时清除。两份历史 JSON 为脱敏证据；报告仅引用模型名称和提示词版本，不把历史服务进程配置推断成当前实测。

待获得本次可用凭据与真实调用授权后，在**该分支**运行一键脚本，复验 `qwen-flash` 的 `/parse → 用户确认 → /run → GET`，保存新的脱敏 `request_id`、`run_id`、输出、指标、轨迹与 SQLite 对照。真实调用通过之前，D3 本次主线复验保持 BLOCKED。

远端推送和创建 D3 PR 须先由组长按本文件的文件清单与结果批准。推荐 D3 PR 目标为更新后的 `main`。D3 进入主线且 PR #12 合入后，再单独移植 D7 后端增量；EvidenceLab 变更独立审查，不混入此 D3 PR。最后与组员 4 在同一版本复验浏览器自然语言闭环，组员 5 可先复跑预览样例。
