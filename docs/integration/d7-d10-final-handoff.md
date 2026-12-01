# AlgoVerse D7–D10 集成交接

验收日期为 2026-12-01（北京时间）。隔离工作树使用 Windows、Python 3.9.13、Node 24.22.0。

## Git

- 本地 `origin/main` 为 `9481f0a`。远端连接重置，最新 main 和 PR 的开放或合并状态待核实。
- D10 独立提交 `08b9083`，位于 `codex/d8-d10-backend-20261130`。
- 候选分支 `codex/d7-d10-integration` 拣入 D8 `498184c`、D9 `ab8ee7e`、D10 `8acc5b5`，以及 AI `2f94581`、算法 `22562d8`、报告路由 `dbaa604`。候选以本地 main 为基线，已有的 D3/D7 历史提交未整支合并。
- [PR #14](https://github.com/yangyang883/AlgoVerse/pull/14) 本地快照 `f1f359b`， [PR #12](https://github.com/yangyang883/AlgoVerse/pull/12) 本地快照 `1c3f6e6`， [PR #7](https://github.com/yangyang883/AlgoVerse/pull/7) 本地快照 `7e8c657`。候选尚未推送或创建 PR。

## D7 浏览器交接

**BLOCKED**。当前环境缺少 `QWEN_API_KEY`，工作台 `frontend/src` 未接入自然语言解析。真实 Qwen 来源、request_id、run_id、SVG 回放、SQLite 回查及错误展示均未取得浏览器证据，浏览器 Mock 路径也尚未执行。

组员 4 可在现有工作台添加自然语言输入，POST `/api/v1/experiments/parse` 后将返回配置填入现有确认界面，保留 `session_id` 并在确认请求转入运行时传递 `X-Session-ID`。验收用例为“请用快速排序将 8、3、5、1、9 从小到大排序。”。目标输出为 `[1,3,5,8,9]`。在浏览器网络面板记录解析、确认、运行和回查的请求 ID，核对执行指标，并用返回轨迹验证播放、暂停、继续、单步和重置。

## 组员 5 评测交接

PR #7 记录的 13 PASS、9 BLOCKED、1 FAIL 属于先前运行。五道 `CFG-0001` 至 `CFG-0005` 和四道 `INV-0001` 至 `INV-0004` 涉及解析请求的历史 503，仍需在真实 Qwen 环境复跑。历史 `EXE-0005` 的 422 由 100 项输入启用动画触发，服务端限制为 40 项。正式复跑前先确认该用例要求的是大规模执行还是动画拒绝。评分规则与 review.status 保持组员 5 的原始版本。浏览器闭环须单独留证。

PR #7 的评测入口为 `evaluation/scripts/run_eval.py` 与 `evaluation/scripts/judge_eval.py`。场景 A 是同输入快排枢轴反例，B 是会话局部修订，C 是知识问答避免伪执行。使用同一候选代码和同一进程配置复跑，保留原始请求、run_id、环境及失败分类。离线单元测试通过数可用于工程质量记录，Qwen 模型准确率需基于真实调用和冻结评分。

## 复现

在候选工作树根目录执行：

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
python -m pytest -q
python -m ruff check backend
python scripts/export_contracts.py --check
python backend/scripts/collect_d8_d10_evidence.py
```

采集脚本使用固定输入、真实排序及临时 SQLite，生成 `docs/evaluation/d8-d10-evidence-handoff.json`。同输入比较使用冒泡与归并，条件变化使用不同数组与 seed。

## 当前验收矩阵

| 功能 | 状态 | 证据 |
| --- | --- | --- |
| 后端全量 pytest | PASS | 235 passed，FAISS 依赖有两条弃用警告 |
| Ruff / OpenAPI 契约 | PASS | Ruff 与 export_contracts.py --check 均成功 |
| npm ci / typecheck / build | PASS | 候选工作树构建成功 |
| D8 工具编排 | PASS | 采集脚本执行真实排序，SQLite 回查一致，未知工具返回 422。测试另覆盖非法参数、预算及超时 |
| D9 公平与条件变化 | PASS | 公平比较为 comparable，条件变化为 not_comparable。测试覆盖跨环境计时排除、缺失 run_id 和无效记录 |
| D10 request_id / run_id / SQLite | PASS | 采集文件含成功持久化和失败拒绝的 JSONL 事件 |
| 执行器与 SQLite 异常、模型超时 | MOCK PASS | pytest 注入故障并验证追踪和脱敏 |
| PR #12 快排策略、反例、演示输入与 TraceEvent | PASS | 候选引擎测试通过，策略与反例的评测脚本待复跑归档 |
| PR #14 AI 模块 | MOCK PASS | 单测通过；真实 Qwen 未执行，服务层的检索引用转换、局部修订建议和模型工具建议映射仍待接线 |
| 真实 Qwen / 浏览器闭环 | BLOCKED | 缺少凭据与前端自然语言入口 |
| 同版本真实 BGE HTTP 来源与浏览器联动 | NOT TESTED | 离线模块测试已运行 |
| 冻结题集重新评分 | NOT TESTED | 需复跑真实 Qwen 和浏览器工作台 |

脱敏样例和运行 ID 均来自候选代码提交 dbaa604 的实际采集文件。模型、Prompt 和知识版本在本次未调用对应路径的样本中为 null。现有日志在真实解析中的模型版本填充仍待补齐。
