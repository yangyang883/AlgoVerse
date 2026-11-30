import pytest
from fastapi.testclient import TestClient

from app.main import app

ALGORITHMS = ("bubble_sort", "insertion_sort", "quick_sort", "merge_sort")
INPUTS = ([], [1], [1, 2, 3], [3, 2, 1], [2, 1, 2], [-2, 0, -1], [5, -5, 5, 0])


@pytest.mark.parametrize("algorithm", ALGORITHMS)
@pytest.mark.parametrize("values", INPUTS)
def test_four_sort_http_round_trip(algorithm, values):
    with TestClient(app) as client:
        response = client.post("/api/v1/experiments/run", json={
            "algorithm": algorithm, "input": {"values": values, "seed": 42},
        })
        assert response.status_code == 200, response.text
        result = response.json()["data"]
        assert result["input"] == values
        assert result["output"] == sorted(values)
        assert result["validation"]["valid"] is True
        assert result["run_id"]
        assert result["metrics"]["comparisons"] >= 0
        assert result["metrics"]["swaps"] >= 0
        assert result["metrics"]["elapsed_ms"] >= 0
        assert result["trace"][0]["type"] == "initial"
        assert result["trace"][-1]["type"] == "complete"
        fetched = client.get(f"/api/v1/experiments/{result['run_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["data"] == result


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_generated_input_is_reproducible(algorithm):
    with TestClient(app) as client:
        config = {"algorithm": algorithm, "input": {"size": 20, "seed": 42}}
        first = client.post("/api/v1/experiments/run", json=config)
        second = client.post("/api/v1/experiments/run", json=config)
        assert first.status_code == second.status_code == 200
        assert first.json()["data"]["input"] == second.json()["data"]["input"]
        assert first.json()["data"]["output"] == second.json()["data"]["output"]


def test_quick_sort_pivot_validation_and_capabilities():
    with TestClient(app) as client:
        capabilities = client.get("/api/v1/algorithms").json()["data"]
        assert {item["name"] for item in capabilities if item["executable"]} == set(ALGORITHMS)
        config = {"algorithm": "quick_sort", "input": {"values": [3, 1, 2]},
                  "parameters": {"pivot_strategy": "random", "seed": 42}}
        response = client.post("/api/v1/experiments/run", json=config)
        assert response.status_code == 200
        assert response.json()["data"]["output"] == [1, 2, 3]
        config["parameters"]["pivot_strategy"] = "unknown"
        assert client.post("/api/v1/experiments/run", json=config).status_code == 422
