# D7 前端真实后端集成

基线：`codex/d7-integration-preview`，`7f7403f`。此次改动的 PR 应指向该预览分支，避免把尚未合入 main 的后端依赖混入前端 diff。

## 页面与数据流

- 左栏调用真实 `/conversations` 和 `/chat`，展示问题、检索摘要、sources、加载状态与可重试错误。明确标注非 Qwen 生成式 RAG；不将自然语言猜测为已确认的实验配置。
- 中栏支持四排序；SVG 依据后端每个事件的 `array` 快照更新，处理 initial/compare/swap/write/pivot/complete。没有快照时仅应用服务端明确给出的 swap 索引或 write 值；不调用浏览器排序来补轨迹。
- 右栏允许修改显式数组、规模、分布、数据 seed、快速排序 pivot_strategy/seed 和可视化开关。草稿与后端确认配置分开，编辑后禁止直接运行。
- 确认复用 `/conversations/{id}/revise`。后端当前不支持删除 parameters 字段，因此从快速排序切到其他排序时创建新会话，避免遗留非法参数；聊天记录在页面保留。
- 运行原样提交后端返回的确认配置，附 `X-Session-ID`；指标、验证和最终输出来自响应。结果标题始终标记实际运行算法，切换草稿不冒充新实验结果。
- 按 run_id 调用真实 GET 回查 SQLite，并区分历史结果与当前草稿。
- HTTP 封套、非 JSON 代理错误、断网和客户端超时统一处理。显示 HTTP 状态、错误码、消息和 request_id；409 会话/配置冲突清除失效确认态，要求重新确认。

## 结构

`App.vue` 协调会话和工作区；`lib/api.ts` 封装 HTTP；`lib/config.ts` 做边界校验及配置归一化比较；`lib/trace.ts` 纯函数重放服务端事件；`SortPlayer.vue` 管理 SVG 和唯一播放计时器。暂停、拖动进度、新结果和卸载都会停止旧计时器，速度变化重新调度。

聊天类型从 Pydantic 源模型生成：在 `scripts/export_contracts.py` 中补入已有的 ChatRequest/ChatResult，再统一导出，不手改生成的 TypeScript。

## 可复现验证

```powershell
# backend 虚拟环境安装按主 README
cd frontend
npm ci --legacy-peer-deps
npm test
npm run build

# 使用本机已有 Chrome 或安装 Playwright Chromium
$env:BROWSER_PATH='C:/Program Files/Google/Chrome/Application/chrome.exe'
$env:E2E_PYTHON=(Resolve-Path ../backend/.venv/Scripts/python.exe).Path
npm run test:e2e

# 完整真实检索测试：需要 BGE 模型能下载或已经缓存
$env:E2E_REAL_CHAT='1'
npm run test:e2e
```

测试自动启动 8011 后端和 5178 前端，使用隔离 `.runtime/frontend-e2e.sqlite`；不依赖 8000 端口上的未知服务。真实 BGE 使用后端默认 `BAAI/bge-small-zh-v1.5` 及仓库 `faiss_index_bge.bin`。若预先设置 `HF_HOME`，预热和服务进程应使用同一目录。

单元测试中的协议数据仅用于验证异常/重放边界。浏览器的四排序、每帧快照、指标、SQLite、配置修订均来自实际 Python 服务。网络错误测试主动中断 `/chat` 连接，属于故障注入；真实 404/409 直接由后端产生。BGE 问答单独由 `E2E_REAL_CHAT=1` 开启，不设替身回退。

Frontend CI 执行单元测试、类型/生产构建与真实排序 HTTP 浏览器测试；CI 默认未安装 BGE 权重，真实聊天用例会明确跳过，不能据此宣称 CI 验证了检索质量。运行环境固定 Ubuntu 24.04，与锁文件中的 Playwright 版本保持兼容。

## 实际验收记录（2026-11-30）

- Windows 本地：前端 20 项单元测试通过，TypeScript 检查及 Vite 生产构建通过。
- 后端：187 项 pytest 测试通过；Ruff 与生成契约一致性检查通过。两个第三方依赖弃用警告不影响执行。
- Chrome + 真实 Python HTTP 服务：10 项浏览器测试全部通过（33.8 秒），包括四排序每一帧与服务端快照一致、指标、SQLite 回查、播放控制、算法参数修订、空数组及规模边界、404/409、断网恢复和真实 BGE 检索。
- 聊天使用缓存的 `BAAI/bge-small-zh-v1.5` 模型与仓库 BGE 索引，返回检索摘要及来源；未使用模拟回答。这里只验证实际调用和展示，不代表完成检索质量评测。
- 修复 Windows 中文用户名/目录下 FAISS 加载失败：Python 读取索引字节，FAISS 从内存反序列化，不依赖原生文件路径或临时目录。新增中文路径回归用例。
- 桌面 1440px、手机 390px 实际截图如下；手机自动断言页面无横向溢出。截图中的排序与问答均来自上述真实服务。

![桌面真实运行](screenshots/d7-desktop.png)

[查看手机完整运行截图](screenshots/d7-mobile.png)

## 范围与边界

- 截断轨迹显示警示，只播放收到的部分，不伪造 complete；最终输出仍在验证区展示。
- 动画限制 40 项，无动画最多 2,000 项。空数组、负数、重复值可运行；为避免 JavaScript 精度丢失，手动整数和 seed 限定为安全整数。
- 当前展示的是数组槽位变化，不追踪重复元素的身份，不能用柱状图证明排序稳定性。
- 模型 API key 不进入前端。首次检索可能需要模型下载，建议先预热，前端请求超时为 120 秒。
- 后端单进程会话会过期；本次不引入跨刷新会话持久化，也不实现 Qwen `/parse` 或生成式回答。
