# D7 集成验收与交接（2026-11-29）

隔离分支 `codex/d7-integration-preview` 组合 PR #6 (`6cc1a05`)、组员 3 D3 接线和 PR #12 (`e9f4d3f`)；这是未推送的预览分支，不能直接当作独立 D3 PR 合入 main。

| 项目 | 状态 | 实测证据或缺口 |
|---|---|---|
| 真实 Qwen `/parse` | BLOCKED | 本次环境无 QWEN_API_KEY；历史 D3 真实验收不计作本分支复验。替身测试为 MOCK PASS。 |
| 四排序 HTTP | PASS | 临时 Uvicorn localhost 中四种算法的 `/run` 和 GET run_id 均为 200；[3,1,2] 均输出 [1,2,3]，含真实指标、TraceEvent、validation。32 项 HTTP 测试覆盖空、单元素、已排序、逆序、重复、负数与固定 seed。 |
| SQLite 回查 | PASS | 四个 localhost run_id 的读取结果与执行响应一致，数据库位于隔离临时目录。 |
| 真实 BGE/FAISS `/chat` | PASS（基础检索） | 隔离虚拟环境加载 `BAAI/bge-small-zh-v1.5`；localhost `/chat` 200，返回 `SORT-011,SORT-012,SORT-002,SORT-015`，均存在于 `knowledge/index/faiss_index_bge.meta.json`；知识版本 `kb-v1.0.0`。回答为检索摘要，并非 Qwen 生成。 |
| 多轮局部修订 | PASS（后端） | pytest：先改 input.values，seed 保持 42；再切 quick_sort 和随机枢轴参数；带 X-Session-ID 运行并核对 last_run_id。localhost 另验 size 20→30 且 seed 保持 42。 |
| 统一错误封套 | MOCK PASS | 后端测试覆盖 409、422、503、504 和 request_id；本次未执行真实 Qwen 异常。 |
| transcript 安全 | PASS（回归） | 虚构密钥、个人信息、模型正文和错误详情不落盘。 |
| EvidenceLab | PASS（本地回归） | 12 项测试覆盖持久化指标、失败 run_id、并发领取、最终写入失败、过期 running 和历史报告失效。 |
| 前端构建 | PASS | npm ci、typecheck、build 通过。 |
| 前端聊天/配置/动画实操 | NOT TESTED | 组员 4 页面联调尚需进行。 |
| GitHub CI | NOT TESTED | 本分支尚未推送，PR #1、#6、#12 有合并依赖。 |

完整后端 pytest：186 passed、2 条依赖弃用提示；全后端 Ruff、契约 --check 通过。隔离虚拟环境 pip check 无依赖冲突。全局 Anaconda 环境的 sentence_transformers 导入因 optree 原生访问冲突退出；隔离环境中的真实 BGE HTTP 已通过。

## 组员 4 可直接调用

1. `POST /api/v1/conversations`：`{"config":{"algorithm":"bubble_sort","input":{"values":[3,1,2],"seed":42}}}`，保存 `data.session_id`。
2. `POST /api/v1/conversations/{session_id}/revise`：`{"changes":{"input.values":[4,1,3]}}`；下一轮可用 `{"changes":{"algorithm":"quick_sort","parameters.pivot_strategy":"random","parameters.seed":7}}`。
3. 将修订响应的 `data.last_config` 原样提交 `POST /api/v1/experiments/run`，带 `X-Session-ID: {session_id}`，再 GET `/api/v1/experiments/{run_id}`。
4. `POST /api/v1/chat`：`{"session_id":"...","message":"快速排序最坏情况"}`；`data.sources` 是索引中的真实 source_id。`POST /api/v1/experiments/parse` 的已有会话必须带明确的 `confirmed_changes`；响应 config 才是后端确认值。409 冲突不得覆盖已确认状态。

## 组员 5 可直接使用

排序成功响应含 `request_id`、`run_id`、完整 `config`、`input/output`、`metrics`、`validation`、`trace`、`trace_truncated`；GET run_id 可回查。`/chat` 的 sources 与知识索引 source_id 对应。错误响应为 `{"data":null,"error":{"code":"...","message":"..."},"request_id":"..."}`。不要把 Mock parse 或检索摘要标为真实 Qwen 评分结果；评分规则和 review.status 未修改。

## 正式闸门

组员 1 需审查修复 PR #1；PR #6 合入 main 后建立干净 D3 PR 并复验真实 Qwen。组员 2 PR #12 合入后重新移植四排序 HTTP 接线。组员 4 浏览器聊天、配置确认与轨迹播放、以及新分支 GitHub CI 尚未验收。D7 正式闸门维持 **BLOCKED**。
