from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.experiments import ExperimentRecord, database_engine
from app.main import app


def _run(client, algorithm="bubble_sort", values=None, seed=42, distribution="random", parameters=None):
    config = {"algorithm": algorithm, "input": {"values": values or [3, 1, 2],
              "seed": seed, "distribution": distribution}, "parameters": parameters or {}}
    response = client.post("/api/v1/experiments/run", json=config)
    assert response.status_code == 200
    return response.json()["data"]


def _compare(client, *runs, mode="fair"):
    return client.post("/api/v1/experiments/compare", json={
        "run_ids": [run["run_id"] for run in runs], "mode": mode,
    })


def test_fair_comparison_uses_persisted_same_input_and_metric_definitions(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "fair.db"))
    with TestClient(app) as client:
        bubble = _run(client)
        merge = _run(client, "merge_sort")
        response = _compare(client, bubble, merge)
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["same_input"] is True
        assert data["comparison_status"] == "comparable"
        assert set(data["comparable_metrics"]) == {"comparisons", "swaps", "elapsed_ms"}
        assert data["runs"] == [bubble, merge]


def test_same_length_or_seed_never_proves_same_actual_array(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "arrays.db"))
    with TestClient(app) as client:
        first = _run(client, values=[3, 1, 2], seed=42)
        second = _run(client, values=[3, 2, 1], seed=42)
        rejected = _compare(client, first, second)
        assert rejected.status_code == 409
        assert rejected.json()["error"]["code"] == "COMPARISON_CONFLICT"
        shift = _compare(client, first, second, mode="condition_shift")
        assert shift.status_code == 200
        assert shift.json()["data"]["comparison_status"] == "not_comparable"
        assert "input.values" in shift.json()["data"]["changed_variables"]
        assert shift.json()["data"]["comparable_metrics"] == []


def test_condition_shift_identifies_size_distribution_seed_and_parameters(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "shift.db"))
    with TestClient(app) as client:
        first = _run(client, "quick_sort", [3, 1, 2], seed=42,
                     parameters={"pivot_strategy": "first"})
        second = _run(client, "quick_sort", [4, 3, 2, 1], seed=99,
                      distribution="reversed", parameters={"pivot_strategy": "random", "seed": 7})
        response = _compare(client, first, second, mode="condition_shift")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["comparison_status"] == "not_comparable"
        assert {"input.size", "input.distribution", "input.seed", "input.values",
                "parameters"}.issubset(set(data["changed_variables"]))
        assert not data["comparable_metrics"]


def test_environment_difference_limits_timing_but_keeps_counts(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "environment.db"))
    with TestClient(app) as client:
        first, second = _run(client), _run(client, "merge_sort")
        with Session(database_engine()) as session, session.begin():
            row = session.get(ExperimentRecord, second["run_id"])
            env = dict(row.execution_environment)
            env["machine"] = "other-machine"
            row.execution_environment = env
        response = _compare(client, first, second)
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["comparison_status"] == "partially_comparable"
        assert set(data["comparable_metrics"]) == {"comparisons", "swaps"}
        assert "elapsed_ms" not in data["comparable_metrics"]


def test_corrupt_metrics_validation_and_history_never_rank(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "corrupt.db"))
    with TestClient(app) as client:
        first, second = _run(client), _run(client)
        with Session(database_engine()) as session, session.begin():
            row = session.get(ExperimentRecord, second["run_id"])
            row.algorithm_version = "bubble_sort:v0"
            row.metrics = {"comparisons": 3.0}
            row.validation = {"valid": False, "reason": "corrupt"}
        response = _compare(client, first, second)
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["comparison_status"] == "not_comparable"
        assert data["comparable_metrics"] == []
        assert data["comparison_reasons"]


def test_missing_run_returns_404(tmp_path, monkeypatch):
    monkeypatch.setenv("ALGOVERSE_DB_PATH", str(tmp_path / "missing.db"))
    with TestClient(app) as client:
        first = _run(client)
        response = client.post("/api/v1/experiments/compare", json={
            "run_ids": [first["run_id"], "does-not-exist"],
        })
        assert response.status_code == 404
        assert response.json()["request_id"] == response.headers["X-Request-ID"]
