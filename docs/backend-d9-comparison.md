# D9 持久化实验比较语义

现有 `POST /api/v1/experiments/compare` 仍接受 `{"run_ids":["...","..."]}`，其响应继续只有 `runs`、`same_input`，异输入错误码仍为 `CONTEXT_CONFLICT`。显式提交 `"mode":"fair"` 或 `"mode":"condition_shift"` 时启用 D9 说明字段：`comparison_status`（`comparable`、`partially_comparable`、`not_comparable`）、`comparison_reasons`、`comparable_metrics`、`changed_variables`。读取对象始终是 SQLite `experiments` 中已保存的真实运行。

公平对照要求实际输入数组一致，不能由长度或 seed 推定。规模、分布、seed 等输入条件变化会降低可比较性；不同实际输入在显式公平模式返回 409 `COMPARISON_CONFLICT`。`condition_shift` 可接受不同输入并列出规模、分布、seed、数组、算法参数及环境的变化，但不会生成公平性能排名，状态为 `not_comparable`。不存在的 run_id 返回 404。

比较前检查持久化配置、输入输出、验证、算法与 Schema 版本、指标定义。`elapsed_ms` 仅在 Python、机器、系统、处理器、计时器及执行模式元数据齐全且相同时列为可比较指标；不满足时 `comparisons` 与 `swaps` 仍可单独列为可比较。返回原始指标和限制理由，不生成速度优劣排名。

真实 HTTP 与 SQLite 用例在 `backend/tests/test_comparison_semantics.py`：冒泡与归并的同数组公平对照、同 seed 异数组、规模/分布/参数变化、环境差异、损坏历史记录及缺失 run_id。测试在隔离数据库中实际运行，结果以本分支完整回归记录为准。EvidenceLab 保持独立服务与提交，没有在本次更改其报告逻辑。
