"""Collect fixed local HTTP/SQLite evidence without Qwen credentials or live user data."""

import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.db.experiments import load_result
from app.main import app

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/evaluation/d8-d10-evidence-handoff.json"


def request(client, path, body):
    response = client.post(path, json=body)
    return {"http_status": response.status_code, "body": response.json(),
            "x_request_id": response.headers.get("X-Request-ID")}


def run():
    with tempfile.TemporaryDirectory(prefix="algoverse-d10-") as temp:
        os.environ["ALGOVERSE_DB_PATH"] = str(Path(temp) / "runs.db")
        os.environ["ALGOVERSE_AUDIT_PATH"] = str(Path(temp) / "audit.jsonl")
        with TestClient(app) as client:
            configs = [
                {"algorithm": "bubble_sort", "input": {"values": [3, 1, 2], "seed": 42}},
                {"algorithm": "merge_sort", "input": {"values": [3, 1, 2], "seed": 42}},
                {"algorithm": "bubble_sort", "input": {"values": [2, 3, 1], "seed": 43}},
            ]
            executions = [request(client, "/api/v1/tools/execute", {
                "calls": [{"tool_name": "run_experiment", "config": config}],
            }) for config in configs]
            runs = [item["body"]["data"]["runs"][0] for item in executions]
            fetched = [client.get(f"/api/v1/experiments/{item['run_id']}").json()["data"]
                       for item in runs]
            assert all(run == row == load_result(run["run_id"]).model_dump(mode="json")
                       for run, row in zip(runs, fetched))
            fair = request(client, "/api/v1/experiments/compare", {
                "run_ids": [runs[0]["run_id"], runs[1]["run_id"]], "mode": "fair",
            })
            shift = request(client, "/api/v1/experiments/compare", {
                "run_ids": [runs[0]["run_id"], runs[2]["run_id"]], "mode": "condition_shift",
            })
            rejected = request(client, "/api/v1/tools/execute", {
                "calls": [{"tool_name": "unknown_tool", "config": configs[0]}],
            })
        audit = [json.loads(line) for line in Path(os.environ["ALGOVERSE_AUDIT_PATH"])
                 .read_text(encoding="utf-8").splitlines()]
        evidence = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "source_commit_before_evidence": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "execution": [{"request_id": item["body"]["request_id"],
                           "run_id": run["run_id"], "config": run["config"],
                           "input": run["input"], "output": run["output"],
                           "metrics": run["metrics"], "validation": run["validation"],
                           "trace_count": len(run["trace"]), "sqlite_get_equal": True}
                          for item, run in zip(executions, runs)],
            "fair": {"request_id": fair["body"]["request_id"],
                     "comparison_status": fair["body"]["data"]["comparison_status"],
                     "comparable_metrics": fair["body"]["data"]["comparable_metrics"]},
            "condition_shift": {"request_id": shift["body"]["request_id"],
                                "comparison_status": shift["body"]["data"]["comparison_status"],
                                "changed_variables": shift["body"]["data"]["changed_variables"]},
            "rejected": {"request_id": rejected["body"]["request_id"],
                         "http_status": rejected["http_status"],
                         "error": rejected["body"]["error"],
                         "successful_run_created": False},
            "audit": audit,
            "model_version": None, "prompt_version": None,
            "knowledge_version": None,
        }
        assert rejected["http_status"] == 422
        assert fair["body"]["data"]["comparison_status"] == "comparable"
        assert shift["body"]["data"]["comparison_status"] == "not_comparable"
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Evidence saved: {OUTPUT}")


if __name__ == "__main__":
    run()
