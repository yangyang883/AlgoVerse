# 评测固定场景（D8–D9）

对应 `docs/guides/member-5-evaluation/d06-d10.md`：D8 场景 A、D9 场景 B/C。全部走真实后端，无模拟数据。

| 场景 | 脚本 | 说明 |
|---|---|---|
| A | `scenario_a_quicksort_degeneration.py` | 有序输入快排首枢轴退化 vs random 枢轴，保留数组、指标和原始 run_id |
| B | `scenario_b_conversation_revision.py` | 会话局部修订（只改 `algorithm`，不覆写 values）+ 同输入 `compare` |
| C | `scenario_c_qa_no_fake_exec.py` | Dijkstra/KMP 问答，校验不返回 `run_id`、不出现伪执行措辞 |

## 运行方式（后端在 `http://127.0.0.1:8000`）

```bash
python evaluation/scenarios/scenario_a_quicksort_degeneration.py --base-url http://127.0.0.1:8000 --n 16 --seed 42
python evaluation/scenarios/scenario_b_conversation_revision.py --base-url http://127.0.0.1:8000
python evaluation/scenarios/scenario_c_qa_no_fake_exec.py --base-url http://127.0.0.1:8000
```

## 约定

- 证据输出到 `evaluation/results/scenarios/scenario-<a|b|c>-<UTC时间戳>/evidence.json`。
- 退出码 `0` = 必需断言全部通过；`1` = 有断言失败（不吞错误）。
- 场景 A 的 `n` 必须 `<=40`（后端 `visualization.enabled=true` 时限制 40 条；更大规模请关动画）。
- 场景 C 当前为 BGE/FAISS 基础检索摘要，非 Qwen 生成式 RAG；答案语义正确性需人工复核，脚本只做格式与「不假称执行」初筛。

## 最近一次真实运行证据

见 `evaluation/results/scenarios/` 下各 `scenario-*` 目录；D10 对照方案见 `docs/evaluation-comparison-plan.md`。
