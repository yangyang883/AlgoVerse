"""Compare persisted experiment evidence without inferring fairness from seed or size."""

from sqlalchemy.orm import Session

from app.db.experiments import ExperimentRecord, database_engine, load_result
from app.schemas.models import CompareResult

ENV_KEYS = ("python", "machine", "system", "processor", "timer", "execution_mode")


class ComparisonMissing(Exception):
    pass


class ComparisonConflict(Exception):
    pass


def _changes(runs, records):
    fields = {
        "algorithm": [run.config.algorithm for run in runs],
        "input.size": [run.config.input.size for run in runs],
        "input.distribution": [run.config.input.distribution for run in runs],
        "input.seed": [run.config.input.seed for run in runs],
        "input.values": [run.input for run in runs],
        "parameters": [run.config.parameters for run in runs],
        "environment": [row.execution_environment for row in records],
    }
    return [name for name, values in fields.items() if any(value != values[0] for value in values[1:])]


def compare_persisted(run_ids: list[str], mode: str) -> CompareResult:
    with Session(database_engine()) as session:
        records = [session.get(ExperimentRecord, run_id) for run_id in run_ids]
        if any(row is None for row in records):
            raise ComparisonMissing("Experiment not found")
        try:
            runs = [load_result(run_id) for run_id in run_ids]
        except (ValueError, TypeError) as exc:
            raise ComparisonConflict("Persisted experiment is invalid") from exc
        if any(run is None for run in runs):
            raise ComparisonMissing("Experiment not found")
        same_input = all(run.input == runs[0].input for run in runs[1:])
        if mode == "fair" and not same_input:
            raise ComparisonConflict("Experiments must use the same actual input")
        changed = _changes(runs, records)
        reasons = []
        for run, row in zip(runs, records):
            if (row.experiment_config != run.config.model_dump(mode="json")
                    or row.input_data != run.input or row.output_data != run.output
                    or row.metrics != run.metrics or row.algorithm != run.config.algorithm
                    or row.seed != run.config.input.seed):
                reasons.append("Persisted config or result is inconsistent")
            if run.config.input.values is not None and run.config.input.values != run.input:
                reasons.append("Explicit input differs from persisted input")
            if run.status != "completed" or not run.validation.valid or run.output != sorted(run.input):
                reasons.append("Execution or output validation failed")
            if not row.algorithm_version:
                reasons.append("Algorithm version is missing")
        if len({run.config.schema_version for run in runs}) != 1:
            reasons.append("Schema versions differ")
        if any(set(run.config.metrics) != set(runs[0].config.metrics) for run in runs[1:]):
            reasons.append("Requested metric sets differ")
        for algorithm in {row.algorithm for row in records}:
            if len({row.algorithm_version for row in records if row.algorithm == algorithm}) != 1:
                reasons.append("Algorithm versions differ for the same algorithm")
        if mode == "fair" and any(name in changed for name in (
            "input.size", "input.distribution", "input.seed", "input.values",
        )):
            reasons.append("Input conditions differ; this is not a fair comparison")
        if mode == "condition_shift":
            reasons.append("Condition shift is not a fair performance comparison")

        comparable = []
        if not any(reason in reasons for reason in (
            "Persisted config or result is inconsistent", "Execution or output validation failed",
            "Explicit input differs from persisted input",
            "Algorithm version is missing", "Schema versions differ",
            "Algorithm versions differ for the same algorithm",
            "Input conditions differ; this is not a fair comparison",
        )) and mode == "fair":
            metrics = set.intersection(*(set(run.config.metrics) for run in runs))
            for metric in sorted(metrics):
                definitions = [(row.execution_environment or {}).get("metric_definitions", {}).get(metric)
                               for row in records]
                if any(metric not in row.metrics for row in records) or not all(definitions) \
                        or len(set(definitions)) != 1:
                    reasons.append(f"Metric {metric} is missing or has different definitions")
                    continue
                if metric == "elapsed_ms":
                    environments = [row.execution_environment or {} for row in records]
                    if any(any(not env.get(key) for key in ENV_KEYS) for env in environments) \
                            or any(tuple(env.get(key) for key in ENV_KEYS) != tuple(
                                environments[0].get(key) for key in ENV_KEYS) for env in environments[1:]):
                        reasons.append("Timing environments differ or are incomplete")
                        continue
                comparable.append(metric)
        status = ("comparable" if comparable and not reasons and
                  len(comparable) == len(set(runs[0].config.metrics)) else
                  "partially_comparable" if comparable else "not_comparable")
        return CompareResult(
            runs=runs, same_input=same_input, comparison_status=status,
            comparison_reasons=sorted(set(reasons)), comparable_metrics=comparable,
            changed_variables=changed,
        )
