# AlgoVerse D7–D10 验收交接

2026-12-01（北京时间）。验收代码为 `44cd7c3ad51c0209486ae0b75928cfd13449e6ef`，运行环境为 Windows、Python 3.9.13、Node 24.22.0、Microsoft Edge。真实 BGE 使用项目已有虚拟环境和缓存模型。默认 Anaconda 环境在导入 PyTorch 的 optree 扩展时发生原生访问冲突，使用项目虚拟环境重跑后返回 200。

## 验收矩阵

| 项目 | 状态 | 本轮证据 |
| --- | --- | --- |
| 后端完整回归 | PASS | pytest 246 passed，2 条依赖弃用警告；Ruff 和 OpenAPI 契约通过 |
| 前端 | PASS | Vitest 20 passed，typecheck 和 build 通过 |
| D7 REAL QWEN | PASS | 修复版 9b5c56f 经 qwen-flash 和 Edge 真实验收；输入 [3,1,2]，输出 [1,2,3]，7 条 TraceEvent，SQLite 回查与报告一致。 |
| D7 Edge 浏览器闭环 | MOCK PASS | 解析替身；真实执行、13 条 SVG 轨迹事件、播放/暂停/继续/单步/重置、SQLite 回查；503 错误和请求 ID 可见 |
| 四排序 | PASS | 真实 HTTP 上的冒泡、插入、快排、归并均得到 [1,3,5,8,9] |
| D6 RAG 来源 | PASS | 真实 BGE/FAISS，HTTP 200；SORT-009、SORT-010、SORT-011、SORT-013 同时出现在正文和 sources，可在 knowledge/documents/sorting-knowledge.json 核查 |
| D7 局部修订 | PASS | 回归验证规模字段预览保留会话，显式调用 revise 后才更新 |
| D8 工具编排 | PASS | 唯一执行入口覆盖真实运行和 SQLite 写入；真实 HTTP 未知工具返回 422 |
| 模型结构化工具建议 | MOCK PASS | Planner 替身输出 run_registered_algorithm，解析仅返回经校验的 run_experiment 提案。显式提交 tools/execute 后执行；其他模型建议未接入排序执行 |
| D9 比较 | PASS | 同一有序输入两种枢轴策略分别比较 190 和 66 次，公平比较为 comparable；条件变化为 not_comparable |
| D10 解释及审计 | PASS | GET report 由已存运行结果生成，缺失运行返回 404；实际 HTTP 采集 17 条关联审计事件 |
| D10 Qwen 模型元数据 | BLOCKED | 样本无真实模型调用，模型及 Prompt 版本仍需在正式 Qwen 复跑中核验 |
| EXE-0005 | PASS | 真实 HTTP 中 100 项、动画开启返回 422；关闭动画后返回 200，排序正确且 trace 为空，GET 回查一致 |
| 冻结题集完整重评 | NOT TESTED | 本轮复验了 EXE-0005 的两种请求语义；未改题集或评分规则 |

证据见 `docs/evaluation/d7-http-browser-acceptance.json`。该文件包含 EXE-0005 两个原始请求、完整响应、回查响应、四排序 run_id、D9 比较及脱敏审计事件。历史 D8–D10 采集保留在 `docs/evaluation/d8-d10-evidence-handoff.json`。

## 给组员 4 的接口接线

补丁沿用工作台配置确认、排序执行与播放器。解析后预览配置，等待用户确认，再开放运行按钮。用同一份原始配置执行可以保留模型给出的 metrics 和 parameters。

```js
const text = "请用快速排序将 8、3、5、1、9 从小到大排序。";
async function call(path, body, headers = {}) {
  const response = await fetch("/api/v1" + path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
  const envelope = await response.json();
  if (!response.ok || envelope.error) {
    throw new Error(`${envelope.error?.message ?? response.status} (${envelope.request_id})`);
  }
  return envelope;
}

const parsed = await call("/experiments/parse", { text });
// data 含 config、session_id、source、requires_confirmation、suggested_changes 和 tool_proposals。
// 界面在此展示 parsed.data.config，以下调用由用户确认后的运行按钮触发。
const execution = await call("/experiments/run", parsed.data.config, {
  "X-Session-ID": parsed.data.session_id,
});
// data 含 run_id、output、metrics 和 trace。播放器消费 trace 原始事件。
const stored = await call("/experiments/" + encodeURIComponent(execution.data.run_id));
```

多轮预览可向 parse 发送 `{text, session_id}`。有 `suggested_changes` 时应先展示变更，确认后 POST `/conversations/{session_id}/revise`，请求体为 `{changes: suggested_changes}`。有工具提案时，只在用户确认后调用 `POST /tools/execute`，请求体为 `{session_id, calls: tool_proposals}`。需要解释时 GET `/experiments/{run_id}/report`。

Edge 证据使用解析 request_id `7f8280a7-338d-4971-bc95-9d81a7666a13`、运行 request_id `a3af9369-e0dd-4d7b-82fe-f9e5e11885d7`、run_id `ad63ffa2-debc-40c3-a840-f852c32c2728`，输出 `[1,3,5,8,9]`。

## 给组员 5 的 EXE-0005 口径

保留 40 项动画上限和现有 422 契约。自动关动画会改变明确请求的表现形式，因此响应说明限制和关闭后重试的选项，由用户确认再发送新请求。100 项执行的 run_id 为 `7ed016b0-4768-469d-8d2e-fadf50bd55b0`。建议在冻结评测的下一版分别定义大规模执行成功与动画上限拒绝两种 expected。本轮保留 PR #7 的规则与 review.status。

## Git

12 月 1 日正式交付复跑使用集成代码 f1f69aaf150703d1812f00b51864ddf65cb0cc41，后端 246 项及前端 20 项通过。实时 GitHub 核验显示 main 为 9481f0a，成员 PR #14 为 860c4c0，#12 为 c4c52a6，#7 为 7e8c657，三个 PR 均为 open、未合并。#14 的新版增量尚未进入本轮已验收候选。四个交付分支均已推送并创建开放的 Draft PR。

候选分支 `codex/d7-d10-integration` 的本轮提交为 `731039a`（AI 服务与 EXE 回归）、`47934f2`（前端接线）、`bb54663`（PR #12 增量测试）和 `44cd7c3`（待确认配置运行门禁）。D10 原独立提交为 `08b9083`，主线基线上的等效提交为 `8acc5b5`。

| PR 分支 | 提交 | 目标分支 | GitHub |
| --- | --- | --- | --- |
| codex/d7-d10-backend-core | 8acc5b5 | main | [#19](https://github.com/yangyang883/AlgoVerse/pull/19) |
| codex/d7-d10-ai-service | d6e5b7f | codex/d7-d10-backend-core | [#20](https://github.com/yangyang883/AlgoVerse/pull/20) |
| codex/d7-d10-algorithm | 7d01500 | codex/d7-d10-backend-core | [#21](https://github.com/yangyang883/AlgoVerse/pull/21) |
| codex/d7-d10-browser | 28a145b | codex/d7-d10-ai-service | [#22](https://github.com/yangyang883/AlgoVerse/pull/22) |

AI 和算法分支当前含成员 PR 的增量，若原 PR 先进入 main，需要重新校对待提交范围。候选历史中没有新增凭据文件或 SQLite 数据库文件。D3/D7 已在 main 的提交未重复吸收。

## 复查命令

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
python -m pytest -q
python -m ruff check backend
python scripts/export_contracts.py --check
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

## 截图与剩余阻断

组员 4 可参考 [主线桌面截图](../screenshots/d7-desktop.png) 和 [主线移动端截图](../screenshots/d7-mobile.png)。这两张图为历史界面截图。本轮未采集新的浏览器截图，当前候选的 Mock 浏览器以原始 HTTP、回放操作及 SQLite 回查 JSON 为证据。真实 Qwen 浏览器截图和真实模型请求响应需在安全配置凭据并取得本次外部调用授权后采集。

## PR #14 最新增量复验

本轮交付见 [Draft PR #23](https://github.com/yangyang883/AlgoVerse/pull/23)。远端 PR #14 head 为 `860c4c0`。本次选择性吸收工具建议过滤器及兼容 Provider 适配器，保留后端统一请求 ID、Pydantic 契约、严格建议校验、白名单执行入口与原有审计。上游历史 transcript、原始建议字段及路由覆盖未纳入。工作台新增读取 SQLite 报告的操作。

- 代码提交 `582ab37`、`761ce41`。pytest 248 项通过，Ruff、OpenAPI 契约、前端 20 项测试、typecheck 和 build 均通过。
- Edge 复验为 **MOCK PASS**。见 [请求响应、运行 ID 和审计事件](../evaluation/d7-pr14-mock.json) 及 [截图](../screenshots/d7-pr14-mock.png)。解析使用替身，排序、轨迹、SQLite 回查和报告均实际执行。
- **真实 Qwen BLOCKED**。当前进程未配置 QWEN_API_KEY，未发起任何外部模型请求。组长负责安排安全凭据及授权，组员 3 负责同版本重跑。解析提示词源码版本为 parse-v1.1.0，真实模型版本尚未观测。
- 故意绕过 Planner 的未知工具及多余参数均在服务层被拒绝，返回 422、保留 request_id、无 SQLite 运行记录。预算、超时及失败持久化由既有编排回归覆盖。
- /chat 沿用已验收的 BGE/FAISS 检索摘要及真实来源引用。该端点没有 Qwen 生成步骤，本轮没有重新执行 BGE HTTP 联调。原有真实 BGE 来源证据见 d7-http-browser-acceptance.json。
- 组员 5 可使用本轮 Mock 证据验证工程链路。冻结评测未改，真实模型评分仍待实测。

## PR #23 真实 Qwen 最终验收复查

2026-12-01（北京时间）。本地与 [PR #23](https://github.com/yangyang883/AlgoVerse/pull/23) head 均为 `52649aed80342a38f6f27e21f1bce785c3000b62`。

| 检查 | 结果 |
| --- | --- |
| D7 REAL QWEN | BLOCKED。按应用实际加载方式检查，QWEN_BASE_URL 未配置，QWEN_MODEL 未配置，API Key 不存在。 |
| Edge 浏览器 | 既有同代码版本证据保持 MOCK PASS，见 [Mock 证据](../evaluation/d7-pr14-mock.json) 与 [截图](../screenshots/d7-pr14-mock.png)。本轮没有新增真实模型请求、运行 ID 或截图。 |
| 本地回归 | pytest 248 项通过（2 条依赖弃用警告），前端 20 项通过。Ruff、OpenAPI、TypeScript 和构建通过。 |
| GitHub CI | 当前 head 共四项检查成功，最新 [Backend CI](https://github.com/yangyang883/AlgoVerse/actions/runs/46587848170) 和 [Frontend CI](https://github.com/yangyang883/AlgoVerse/actions/runs/46587848171) 均已完成。 |

组长已明确授权本次外部调用。授权后在同一 SHA 复查时，应用未找到可加载的 .env，进程和 Windows 用户、系统范围均缺少 QWEN_BASE_URL、QWEN_MODEL 和 API Key。真实 Edge 验收保持 BLOCKED，等待启动后端的环境获得安全配置。未创建真实请求、运行记录或截图。授权后重跑与解析、工具建议、报告和审计相关的后端测试 16 项通过，前端 20 项和 TypeScript 检查通过。

## 安全输入凭据后的真实 Edge 复验

在 52649ae 使用真实后端和百炼官方兼容接口，无 Mock Provider。两次浏览器请求均在 Planner 阶段以 HTTP 422 VALIDATION_ERROR 结束，request_id 分别为 c413bd64-a004-4a92-b4e3-3ddc922e9b69 和 677c5ae0-de6f-4477-a3ce-9adefcf12c2a。未取得 source=qwen 的成功响应，未进入配置确认或执行。部署模型标识未从运行进程采集，422 封套与审计未提供更细的校验分类。见 [脱敏失败证据](../evaluation/d7-pr23-real-qwen-failure.json)。

第三次同输入重试仍在 Planner 阶段返回 HTTP 422 VALIDATION_ERROR。request_id 为 90d0711b-a8a5-4bed-8a1a-835ade1fe3bf，验收状态保持 FAIL。

## PR #23 P0 诊断与修复验收

- 旧版 52649ae 的三次 422 保留为历史 FAIL，详见 [历史脱敏证据](../evaluation/d7-pr23-real-qwen-failure.json)。历史请求缺少内部错误分类。
- 诊断版 ccfb2dd 在真实 Edge 的单次请求 285681d3-744b-4695-b8be-03c33cd569df 复现 422。审计确认 planner 阶段为 E-TOOL-ARGS-INVALID。该类别覆盖多个参数检查，当前记录未能区分具体字段。见 [诊断证据](../evaluation/d7-pr23-qwen-diagnostic.json)。
- 修复版 9b5c56f 将提示词升级至 parse-v1.1.1，明确可省略建议，并给出唯一受支持的排序建议参数形状。执行层白名单和 Pydantic 校验继续生效，公共 422 封套兼容原契约。
- 真实验收使用百炼官方 HTTPS 兼容接口及模型标识 qwen-flash。Edge 解析 source=qwen、algorithm=bubble_sort，配置确认后排序正确，validation.valid=true。播放、暂停、继续、单步、重置、SQLite GET 和运行解释均通过。
- 成功解析 request_id 为 eef40d90-d2de-40e7-9523-89ec3a3ede6f，run_id 为 8dcd62b4-2cee-44c5-9179-f310ab478c41。见 [脱敏闭环记录](../evaluation/d7-pr23-qwen-fixed.json) 与 [Edge 截图](../screenshots/d7-pr23-real-qwen.png)。
- 本地 pytest 253 项通过，Ruff、OpenAPI 契约检查通过。该改动不涉及前端代码。
