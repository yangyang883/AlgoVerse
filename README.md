# AlgoVerse

算法问答、实验规划与交互验证平台。当前预览版本支持四种真实排序、SQLite 实验回查、会话配置确认、SVG 轨迹回放与基础 BGE/FAISS 检索问答。**`/chat` 返回检索摘要及来源，不是 Qwen 生成式 RAG。** Qwen `/parse` 的真实验收需单独配置 Provider；P1/P2 边界见 `docs/requirements.md`。

## 技术栈与架构

Vue 3 + TypeScript + Vite + SVG；FastAPI + Pydantic + SQLite/SQLAlchemy + BGE/FAISS。模块化单体结构及数据流见 `docs/architecture.md`。排序由确定性白名单执行，前端只回放后端轨迹，不在浏览器内生成排序结果。

## Windows 安装与启动

需要 Python 3.9+、Node.js 22+、npm 10+。在仓库根目录运行：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

另开终端：

```powershell
cd frontend
npm ci --legacy-peer-deps
npm run dev
```

访问 `http://127.0.0.1:5173`。API 文档：`http://127.0.0.1:8000/docs`；健康检查：`http://127.0.0.1:8000/api/v1/health`。前端 Vite 将 `/api` 代理到本地后端，可通过 `VITE_API_TARGET` 指向其他后端地址。

页面左侧发送知识问题；中间切换冒泡、插入、快速、归并排序；右侧编辑数组或数据生成参数，先“确认配置”再“运行实验”。支持暂停/继续、单步、重置、速度控制和进度定位；底部展示真实指标、输入输出、验证结果及 run_id 回查。动画最多 40 项；关闭动画可运行最多 2,000 项。聊天不自动修改实验配置。

## 环境变量与测试

`ALGOVERSE_DB_PATH` 指定 SQLite 文件；`ALGOVERSE_SESSION_TTL_SECONDS` 和 `ALGOVERSE_MAX_SESSIONS` 配置单进程内存会话。不要提交 `.env`。`QWEN_API_KEY`、`QWEN_BASE_URL`、`QWEN_MODEL` 待组员 1 Provider 接入后才生效。

```powershell
cd backend
python -m pytest -q
python -m ruff check .
cd ..
python scripts/export_contracts.py --check
cd frontend
npm run build
npm test
```

契约源是 `backend/app/schemas/models.py`，生成文件位于 `contracts/` 和 `frontend/src/types/contracts.ts`。接口状态与异常见 `docs/api-contracts.md`；评测对接的实际字段和请求示例见 `docs/backend-evaluation-handoff.md`。

## 协作与进度

五人职责和第一周任务见 `docs/team-responsibilities.md`；详细指导见 `docs/guides/README.md`；20 天路线和验收见 `docs/development-roadmap.md`；PR 规范见 `CONTRIBUTING.md`。本次前端直接基于 `codex/d7-integration-preview` 联调，不代表后端 D7 文档中的 Qwen 等独立阻塞项已经解除。前端设计、测试和已知边界见 `docs/frontend-d7-integration.md`。

## 当前 API

`POST /api/v1/conversations` 创建会话；`GET /api/v1/conversations/{session_id}` 查询；`POST /api/v1/conversations/{session_id}/revise` 修订明示字段。`POST /api/v1/experiments/run` 运行并保存；`GET /api/v1/experiments/{run_id}` 查询结果；`POST /api/v1/experiments/compare` 对照相同实际输入的已保存运行。`POST /api/v1/experiments/parse` 等待组员 1 Provider，现仅 Mock 测试通过。已有会话解析须传 `confirmed_changes`；关联会话的运行配置须与已确认配置一致。会话默认 30 分钟过期、最多 100 个；演示使用单 Worker。错误统一返回 `data/error/request_id`。详见 `docs/backend-evaluation-handoff.md`。
