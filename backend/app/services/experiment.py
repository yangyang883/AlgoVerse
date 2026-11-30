import random
from datetime import datetime, timezone
from uuid import uuid4

from app.engine.registry import CAPABILITIES
from app.engine.sorting import (
    run_bubble_sort,
    run_insertion_sort,
    run_merge_sort,
    run_quick_sort,
)
from app.schemas.models import ExperimentConfig, ExperimentResult, TraceEvent, ValidationResult


def run_experiment(config: ExperimentConfig) -> ExperimentResult:
    if not any(c.name == config.algorithm and c.executable for c in CAPABILITIES):
        raise ValueError("algorithm is not executable")
    source = config.input
    if source.values is not None:
        values = source.values.copy()
    elif source.distribution == "sorted":
        values = list(range(source.size))
    elif source.distribution == "reversed":
        values = list(range(source.size, 0, -1))
    else:
        rng = random.Random(source.seed)
        values = [rng.randint(-1000, 1000) for _ in range(source.size)]
    runners = {
        "bubble_sort": run_bubble_sort,
        "insertion_sort": run_insertion_sort,
        "quick_sort": run_quick_sort,
        "merge_sort": run_merge_sort,
    }
    options = {"trace_enabled": config.visualization.enabled}
    if config.algorithm == "quick_sort":
        options.update(
            pivot_strategy=config.parameters.get("pivot_strategy", "first"),
            seed=config.parameters.get("seed", source.seed),
        )
    execution = runners[config.algorithm](values, **options)
    output = execution.output
    trace = [TraceEvent.model_validate(event) for event in execution.trace]
    valid = output == sorted(values)
    return ExperimentResult(
        run_id=str(uuid4()), status="completed" if valid else "failed", config=config,
        input=values, output=output,
        metrics={"comparisons": execution.comparisons, "swaps": execution.swaps,
                 "writes": execution.writes, "max_recursion_depth": execution.max_recursion_depth,
                 "elapsed_ms": execution.elapsed_ms},
        validation=ValidationResult(valid=valid, reason=None if valid else "output is not sorted"),
        trace=trace, trace_truncated=execution.trace_truncated,
        created_at=datetime.now(timezone.utc),
    )
