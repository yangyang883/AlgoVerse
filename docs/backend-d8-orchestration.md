# D8 受控工具入口

`POST /api/v1/tools/execute` 是结构化工具提案的后端执行入口。请求包含 `calls`（1–3 项）及可选 `session_id`。白名单只有 `run_experiment`（提交现有 `ExperimentConfig`）和 `get_experiment`（提交已有 `run_id`）；执行算法还需同时存在于注册表且在 `CAPABILITIES` 中标记可执行。所有调用先经严格 Pydantic 校验；未知工具、非法参数或超预算在任何副作用前拒绝，重复的同一调用返回 409。

示例：`{"calls":[{"tool_name":"run_experiment","config":{"algorithm":"bubble_sort","input":{"values":[3,1,2]}}}]}`。成功响应为标准 API 信封，`data.status=completed`，`data.runs[0]` 为真实 `ExperimentResult`；按 `run_id` 可从 SQLite 回查。关联会话时复用原有配置确认与互斥规则。未知工具和超调用数返回 422 `TOOL_REJECTED`，重复返回 409 `TOOL_CONFLICT`，缺失 run_id 返回 404，超时返回 504 `TOOL_TIMEOUT`。结果验证失败不会保存 completed 记录。

默认上限 3 次调用、总预算 10 秒，可通过 `ALGOVERSE_TOOL_BUDGET_SECONDS` 调整。同步 CPU 排序不会被中途强制中断；预算在执行前和执行完成后检查，超预算结果不写入 SQLite，也不会标记 completed。没有 `idempotency_key`，客户端重试合法执行可能产生新 run_id；不得宣称已实现幂等。服务端不接受 SQL、表名、数据库路径或模型生成的会话历史。

本地隔离分支首次验收：`python -m pytest -q` 为 190 passed，`python -m ruff check backend` 与 `python scripts/export_contracts.py --check` 通过。真实成功与拒绝调用由 `backend/tests/test_tool_orchestration.py` 在真实 FastAPI 应用和隔离 SQLite 上执行；Provider 未参与，属于后端工具执行验收。
