# D7 真实评测报告 — real-d7-20261130-v4

- 判定时间：2026-11-30T19:04:58+08:00
- 后端：http://127.0.0.1:8000
- 数据集：v0.1
- 汇总：总计 23 · PASS 13 · BLOCKED 9 · FAIL 1

## 分类别

| 类别 | 总数 | PASS | BLOCKED | FAIL |
|---|---|---|---|---|
| knowledge | 5 | 5 | 0 | 0 |
| config_followup | 5 | 0 | 5 | 0 |
| execution_explain | 5 | 4 | 0 | 1 |
| counterexample | 4 | 4 | 0 | 0 |
| invalid_input | 4 | 0 | 4 | 0 |

## 逐题

| case_id | 类别 | 结论 | 建议 review | request_id | backend_run_id | 依据 |
|---|---|---|---|---|---|---|
| KNW-0001 | knowledge | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | 8195e753-565d-4253-bafa-546075498310 | - | - |
| KNW-0002 | knowledge | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | dd26fbfc-1024-4529-99d4-1808f61ee6b3 | - | - |
| KNW-0003 | knowledge | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | d19de6d6-b975-440e-8366-c2a87ac3c4a8 | - | - |
| KNW-0004 | knowledge | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | bce3bee5-1707-4ac1-a4e7-69d7d4f0486b | - | - |
| KNW-0005 | knowledge | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | acd7fd0b-286e-4616-8dd8-c2386dc92af0 | - | - |
| CFG-0001 | config_followup | BLOCKED | draft (blocked: 需 Qwen key) | 62239a84-776e-44ab-bbf0-a3eec09997a5 | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
| CFG-0002 | config_followup | BLOCKED | draft (blocked: 需 Qwen key) | 6ad3a982-7b01-4f00-96cb-2885accd59f6 | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503; MODEL_UNAVAI |
| CFG-0003 | config_followup | BLOCKED | draft (blocked: 需 Qwen key) | 8d15eeca-edf1-4a72-b64f-b0a9f234c78a | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
| CFG-0004 | config_followup | BLOCKED | draft (blocked: 需 Qwen key) | 21c4a3f8-d006-4577-bd5c-a36349e9fd33 | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
| CFG-0005 | config_followup | BLOCKED | draft (blocked: 需 Qwen key) | cbf8bb5d-c1a4-40d5-b7ac-1efd09361f3b | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
| EXE-0001 | execution_explain | PASS | reviewed | 5e7dd370-337c-4ac1-b860-56d73c0b6c8e | 9dc4004a-0601-4da0-b9a1-a5f4ec903bc3 | - |
| EXE-0002 | execution_explain | PASS | reviewed | 1a94f5bd-1b2a-4f01-8912-e8451d88d899 | 9d408816-c02b-44c4-9991-ca120a2a61e6 | - |
| EXE-0003 | execution_explain | PASS | reviewed | 0339cbe4-dfe7-475f-8984-f88685be79d5 | 2b8d92d7-6ceb-4bf4-aa42-ac95e1198807 | - |
| EXE-0004 | execution_explain | PASS | reviewed | aee787cb-ef50-4e65-91d5-fd6fa569bd9e | c532f76c-0e4f-486d-9de2-5223b1df6757 | - |
| EXE-0005 | execution_explain | FAIL | draft (needs_fix) | - | - | HTTP HTTP_422 @ /api/v1/conversations; 会话/配置被拒: {"data":null,"error":{ |
| CEX-0001 | counterexample | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | e7f58eef-3045-4090-bd04-c8be3e29fde3 | - | - |
| CEX-0002 | counterexample | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | 912d9b48-f139-4d8a-b2b8-fd44bf79eff1 | - | - |
| CEX-0003 | counterexample | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | 7be55115-e81e-42b5-bd4d-4761a0d780c5 | - | - |
| CEX-0004 | counterexample | PASS | draft (auto_pass_basic_retrieval; 待人工核 answer_points) | cbeafe22-6282-4cd8-a623-80dc23f9b951 | decd6723-ef3b-4233-b379-2a98a560977a | - |
| INV-0001 | invalid_input | BLOCKED | draft (blocked: 需 Qwen key) | 3216398e-c66d-4d38-ac1b-eaa9d007a1db | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
| INV-0002 | invalid_input | BLOCKED | draft (blocked: 需 Qwen key) | 69f3a04e-d37b-4833-ba86-6e2fe0dcb5c0 | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
| INV-0003 | invalid_input | BLOCKED | draft (blocked: 需 Qwen key) | 6b92673f-0cb0-4d2e-99ba-b1dc49e29df0 | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
| INV-0004 | invalid_input | BLOCKED | draft (blocked: 需 Qwen key) | 7eac6e18-0b9b-437d-a6d4-72c2ca94da34 | - | MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503 |
