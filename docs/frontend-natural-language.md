# D7 自然语言浏览器闭环

基于 main `9481f0a`，复用已合并的四排序工作台，新增真实 `/api/v1/experiments/parse` 前端调用。实现日期：2026-12-02。

## 老师的操作流程

1. 左侧“创建实验”输入：`请用冒泡排序把数组 [3, 1, 2] 从小到大排序，开启动画。`
2. 点击“解析需求”，检查模型返回的算法、数据、种子及动画设置。
3. 点击“采用配置”，在右侧编辑必要参数，再点“确认配置”。这两步都不会运行排序。
4. 点击“运行实验”，查看真实轨迹、指标、验证与 run_id；支持播放/暂停/单步/重置/变速/进度定位。
5. 点击“回查”从 SQLite 取回同一实验。
6. 生成数组的多轮例子：先手动或自然语言创建 6 项随机数组，确认并运行；勾选“基于上次确认配置追问”，输入“只把规模改成 8”，仅勾选“数据规模”，采用、确认、运行。其他字段保持原值，旧 run_id 仍能回查。

“知识问答”保留基础 BGE/FAISS 摘要和来源，与 Qwen 实验解析分开。Dijkstra/KMP 等不在可执行白名单内的算法不会生成可运行配置。

## 实现与兼容性

- `NaturalLanguagePanel.vue` 负责需求、候选预览、取消及字段选择；`proposal.ts` 计算差异并仅应用选择的字段；主工作台继续负责人工确认、运行和轨迹。
- `/parse` 新增可选 `preview_only`（默认 false）。true 模式仅解析、不创建或更新会话；false 保留原 API 行为。Pydantic 为唯一类型来源，OpenAPI、JSON Schema、TypeScript 已重新生成。
- 首次预览不携带 session_id；追问以已确认会话为上下文。解析失败保留需求和原配置，显示 HTTP 状态及 request_id；不会回退到模拟配置。
- 用户采用建议后仍须确认。预览期间禁用编辑和执行，避免待审建议与已运行结果混淆。字段审核可拒绝模型顺带修改的种子、分布等变化。
- 保留模型配置的指标子集与快排可选默认参数；拒绝 JavaScript 无法精确表示的整数。
- 前后端须一起更新，旧后端会拒绝新增 `preview_only` 字段。密钥仅在后端读取，不能放入前端变量。

## 验证边界

本地后端 QWEN_API_KEY、QWEN_BASE_URL、QWEN_MODEL 尚未配置。真实 `/parse` 已实际调用，返回 503 MODEL_UNAVAILABLE；这不是成功解析。**D7 真实 Qwen 浏览器闭环尚待验收，D8 工具确认、D9 对比/反例、D10 执行追踪暂未推进。**

- 前端单元测试覆盖候选字段选择、无关参数保留、空数组、快排默认参数、安全整数及原工作台逻辑。
- 后端测试覆盖预览无副作用、伪造 session_id 不被采用、显式确认、真实运行/SQLite、旧 API 兼容性。
- 浏览器 `contract fixture (not Qwen)` 用例显式拦截解析响应并标注 `source=mock`，用于验证人工审核和多轮交互；运行与回查仍是真实 HTTP。这些测试不计为真实模型成功验收。
- 409/422/503/504 注入测试验证错误恢复；`E2E_EXPECT_NO_QWEN=1` 另行验证缺少凭据的真实 HTTP 503。
- `E2E_REAL_PARSE=1` 开启两个不使用替身的 Qwen 用例：初次完整闭环、只改规模的多轮闭环，检查 source=qwen 并保留截图和 run_id。未配置时明确跳过，CI 绿色不代表这两项通过。

## 复现

先将根目录 `.env.example` 复制为 `.env`，填写真实 QWEN_*，重新启动后端。然后：

```powershell
cd frontend
npm ci --legacy-peer-deps
npm test
npm run build
$env:E2E_PYTHON=(Resolve-Path ../backend/.venv/Scripts/python.exe).Path
$env:BROWSER_PATH='C:/Program Files/Google/Chrome/Application/chrome.exe'
$env:E2E_REAL_PARSE='1'
Remove-Item Env:E2E_EXPECT_NO_QWEN -ErrorAction SilentlyContinue
npm run test:e2e -- --grep 'real Qwen'
```

此命令自动启动 8011 后端与 5178 前端。后端进程需要访问真实模型服务，不可设置为离线替身。BGE 问答可另外设置 `E2E_REAL_CHAT=1`，与 Qwen 模型无关。

## 本次实际结果（2026-12-02）

- 前端：24 项单元测试通过；TypeScript 与生产构建通过。
- 后端：189 项测试通过；Ruff 和生成契约一致性检查通过。
- 本地 Chrome：19 项浏览器用例中 17 项通过、2 项真实 Qwen 用例因无凭据跳过（44.0 秒）。通过项包含真实四排序/SQLite/播放、真实 BGE 问答、2 项显式标注的解析 UI 契约测试、4 项解析错误注入和真实缺凭据 503。
- 调整手机布局为“需求 → 配置 → 结果”后，真实 BGE 与真实 503 两项定向复测通过（18.4 秒），手机 390px 无横向溢出。
- 下面截图来自实际后端返回的缺凭据状态，**不是 Qwen 成功解析演示**。成功的自然语言闭环截图须在密钥配置后补充。

![真实解析入口与缺凭据提示](screenshots/nl-parse-unconfigured.png)

[手机入口截图](screenshots/nl-parse-mobile.png)
