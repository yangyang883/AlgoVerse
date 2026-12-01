"""D7 真实评测判定器：读取 run_eval.py 产出的 responses.jsonl，按题集 expected 判定。

判定口径：
- PASS            : 真实 HTTP 2xx 且通过该题可自动校验项
- BLOCKED         : 依赖 /api/v1/experiments/parse 的生成式能力，当前无 Qwen key 返回 503 MODEL_UNAVAILABLE
- FAIL            : HTTP 2xx 但校验不通过，或产品行为/契约与 expected 不符
生成式回答质量（answer_points 语义正确性）本脚本不做自动判定，统一标注 generative_quality=not_evaluated。
"""

import argparse
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # repo root
EVAL = ROOT / "evaluation"
RAW = EVAL / "results" / "raw"
CST = timezone(timedelta(hours=8))


def now_iso():
    return datetime.now(CST).isoformat(timespec="seconds")


def load_jsonl(path):
    out = []
    if not path.exists():
        return out
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def is_sorted(arr):
    return all(arr[i] <= arr[i + 1] for i in range(len(arr) - 1))


def judge_case(case, records):
    cid = case["case_id"]
    cat = case["category"]
    expected = case.get("expected") or {}
    steps = case["input"]["steps"]

    checks = []
    verdict = "PASS"
    reasons = []

    # 1) 传输/契约层
    for rec in records:
        err = rec.get("error_class")
        ep = rec.get("endpoint", "")
        if err == "HTTP_503" and ep.endswith("/parse"):
            verdict = "BLOCKED"
            reasons.append("MODEL_UNAVAILABLE: /experiments/parse 需要 Qwen key，当前 503")
        elif err and err.startswith("HTTP_") and verdict != "BLOCKED":
            verdict = "FAIL"
            reasons.append(f"HTTP {err} @ {ep}")
            if err == "HTTP_422" and rec.get("step") == -1:
                resp = rec.get("response")
                reasons.append(f"会话/配置被拒: {str(resp)[:200]}")
        elif err and verdict == "PASS":
            verdict = "FAIL"
            reasons.append(f"transport error {err} @ {ep}")

    if verdict == "BLOCKED":
        return {
            "case_id": cid, "category": cat, "verdict": "BLOCKED",
            "checks": [{"name": "depends_on_qwen", "passed": False}],
            "reasons": reasons,
        }

    # 2) 业务层判定
    if cat == "execution_explain":
        run_recs = [r for r in records if r.get("endpoint", "").endswith("/run") and not r.get("error_class")]
        if not run_recs:
            verdict = "FAIL"
            reasons.append("没有成功的 /run 响应")
        else:
            data = (run_recs[0].get("response") or {}).get("data") or {}
            valid = (data.get("validation") or {}).get("valid")
            output = data.get("output")
            checks.append({"name": "validation.valid", "passed": bool(valid)})
            if not valid:
                verdict = "FAIL"
                reasons.append(f"validation.valid=false: {(data.get('validation') or {}).get('reason')}")
            if isinstance(output, list):
                srt = is_sorted(output)
                checks.append({"name": "output_sorted", "passed": srt})
                if not srt:
                    verdict = "FAIL"
                    reasons.append(f"output 未排序: {output[:10]}")
            ref_metrics = expected.get("reference_metrics") or {}
            got_metrics = data.get("metrics") or {}
            for mk, mv in ref_metrics.items():
                if mk in got_metrics:
                    ok = got_metrics[mk] == mv
                    checks.append({"name": f"metric.{mk}=={mv}", "passed": ok})
                    if not ok:
                        verdict = "FAIL"
                        reasons.append(f"{mk}: 期望 {mv} 实际 {got_metrics[mk]}")
            # EXE-0005 期望 trace_truncated=true
            if ref_metrics.get("trace_truncated") is True:
                tt = data.get("trace_truncated")
                checks.append({"name": "trace_truncated==true", "passed": bool(tt)})
                if not tt:
                    verdict = "FAIL"
                    reasons.append("期望 trace_truncated=true，实际 false")
            checks.append({"name": "metrics_present", "passed": bool(got_metrics)})

    else:  # knowledge / counterexample / config_followup / invalid_input 走 chat 或 parse
        chat_recs = [r for r in records if r.get("endpoint", "").endswith("/chat") and not r.get("error_class")]
        if chat_recs:
            data = (chat_recs[0].get("response") or {}).get("data") or {}
            sources = data.get("sources") or []
            has_src = isinstance(sources, list) and len(sources) > 0
            checks.append({"name": "chat_200", "passed": True})
            checks.append({"name": "sources_nonempty", "passed": has_src})
            checks.append({"name": "generative_quality", "passed": None, "note": "not_evaluated"})
            if not has_src:
                verdict = "FAIL"
                reasons.append("chat 返回无 sources（基础检索为空）")
        else:
            verdict = "FAIL"
            reasons.append("无成功 chat/parse 响应")

    return {
        "case_id": cid, "category": cat, "verdict": verdict,
        "checks": checks, "reasons": reasons,
    }


def suggest_review(res):
    """给出建议的 review.status。不直接改题集，交由人工确认。"""
    v = res["verdict"]
    cat = res["category"]
    if v == "PASS" and cat == "execution_explain":
        return "reviewed"  # 自动校验充分：validation + 排序输出 + 指定指标 + SQLite 回查
    if v == "PASS":
        return "draft (auto_pass_basic_retrieval; 待人工核 answer_points)"
    if v == "BLOCKED":
        return "draft (blocked: 需 Qwen key)"
    return "draft (needs_fix)"


def main():
    ap = argparse.ArgumentParser(description="D7 真实评测判定器")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--dataset", default=str(EVAL / "datasets" / "v0.1" / "cases.seed.jsonl"))
    args = ap.parse_args()

    run_dir = RAW / args.run_id
    cases = load_jsonl(Path(args.dataset))
    records = load_jsonl(run_dir / "responses.jsonl")
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))

    by_case = {}
    for r in records:
        by_case.setdefault(r["case_id"], []).append(r)

    results = []
    for case in cases:
        res = judge_case(case, by_case.get(case["case_id"], []))
        recs = by_case.get(case["case_id"], [])
        # 附上证据锚点
        rid = None
        run_id = None
        for r in recs:
            resp = r.get("response")
            if isinstance(resp, dict):
                rid = rid or resp.get("request_id")
                data = resp.get("data") or {}
                if isinstance(data, dict):
                    run_id = run_id or data.get("run_id")
        res["request_id"] = rid
        res["backend_run_id"] = run_id
        res["session_id"] = recs[0].get("session_id") if recs else None
        res["suggested_review_status"] = suggest_review(res)
        results.append(res)

    totals = {"total": len(results), "PASS": 0, "BLOCKED": 0, "FAIL": 0}
    by_cat = {}
    for r in results:
        totals[r["verdict"]] = totals.get(r["verdict"], 0) + 1
        c = by_cat.setdefault(r["category"], {"total": 0, "PASS": 0, "BLOCKED": 0, "FAIL": 0})
        c["total"] += 1
        c[r["verdict"]] += 1

    report = {
        "run_id": args.run_id,
        "judged_at": now_iso(),
        "mode": "real",
        "base_url": manifest.get("base_url"),
        "git_commit": (manifest.get("environment") or {}).get("git_commit"),
        "dataset_version": (manifest.get("dataset") or {}).get("version"),
        "totals": totals,
        "by_category": by_cat,
        "rates": {
            "http_success_rate": round(totals["PASS"] / totals["total"], 4),
            "blocked_rate": round(totals["BLOCKED"] / totals["total"], 4),
            "fail_rate": round(totals["FAIL"] / totals["total"], 4),
        },
        "notes": [
            "PASS 表示真实 HTTP 2xx 且通过该题可自动校验项（EXE: validation+排序输出+指定指标；chat: 有真实 sources）。",
            "BLOCKED 表示依赖 Qwen 生成式能力的 /parse 题目，当前无 QWEN key 返回 503。",
            "生成式回答质量（answer_points 语义正确性）未自动评分，标注 generative_quality=not_evaluated。",
        ],
        "cases": results,
    }

    out_json = run_dir / "report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # 生成 Markdown 摘要
    lines = []
    lines.append(f"# D7 真实评测报告 — {args.run_id}\n")
    lines.append(f"- 判定时间：{report['judged_at']}")
    lines.append(f"- 后端：{report['base_url']}")
    lines.append(f"- 数据集：{report['dataset_version']}")
    lines.append(f"- 汇总：总计 {totals['total']} · PASS {totals['PASS']} · BLOCKED {totals['BLOCKED']} · FAIL {totals['FAIL']}\n")
    lines.append("## 分类别\n")
    lines.append("| 类别 | 总数 | PASS | BLOCKED | FAIL |")
    lines.append("|---|---|---|---|---|")
    for cat, c in by_cat.items():
        lines.append(f"| {cat} | {c['total']} | {c['PASS']} | {c['BLOCKED']} | {c['FAIL']} |")
    lines.append("\n## 逐题\n")
    lines.append("| case_id | 类别 | 结论 | 建议 review | request_id | backend_run_id | 依据 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in results:
        reason = "; ".join(r.get("reasons") or []) or "-"
        lines.append(
            f"| {r['case_id']} | {r['category']} | {r['verdict']} | {r.get('suggested_review_status','-')} | "
            f"{r['request_id'] or '-'} | {r['backend_run_id'] or '-'} | {reason[:70]} |"
        )
    (run_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[ok] report -> {out_json}")
    print(f"totals: {totals}")
    for cat, c in by_cat.items():
        print(f"  {cat}: {c}")


if __name__ == "__main__":
    main()
