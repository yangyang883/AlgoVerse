"""Backend-owned execution boundary for structured tool proposals."""

import os
from time import monotonic

from app.db.experiments import load_result, save_result
from app.engine.registry import CAPABILITIES, is_algorithm_executable
from app.schemas.models import ExperimentResult, ToolExecuteRequest, ToolProposal
from app.services.conversation import conversations
from app.services.experiment import run_experiment

TOOLS = frozenset({"run_experiment", "get_experiment"})
MAX_CALLS = 3


class ToolRejected(Exception):
    pass


class ToolConflict(Exception):
    pass


class ToolTimedOut(Exception):
    pass


class ToolNotFound(Exception):
    pass


class ToolExecutionFailed(Exception):
    pass


def _validate(proposal: ToolProposal) -> None:
    if proposal.tool_name not in TOOLS:
        raise ToolRejected("Unknown tool")
    if proposal.tool_name == "run_experiment":
        if proposal.config is None or proposal.run_id is not None:
            raise ToolRejected("run_experiment requires config only")
        algorithm = proposal.config.algorithm
        if (not is_algorithm_executable(algorithm)
                or not any(c.name == algorithm and c.executable for c in CAPABILITIES)):
            raise ToolRejected("Algorithm is not executable")
    elif proposal.run_id is None or proposal.config is not None:
        raise ToolRejected("get_experiment requires run_id only")


def execute_tools(body: ToolExecuteRequest) -> list[ExperimentResult]:
    """Validate the whole plan before side effects; CPU work finishes before timeout is reported."""
    if len(body.calls) > MAX_CALLS:
        raise ToolRejected("Tool call budget exceeded")
    seen = set()
    for proposal in body.calls:
        _validate(proposal)
        signature = proposal.model_dump_json()
        if signature in seen:
            raise ToolConflict("Repeated tool call")
        seen.add(signature)

    budget_seconds = float(os.getenv("ALGOVERSE_TOOL_BUDGET_SECONDS", "10"))
    if budget_seconds <= 0:
        raise ToolRejected("Tool time budget must be positive")
    deadline = monotonic() + budget_seconds
    runs = []
    for proposal in body.calls:
        if monotonic() >= deadline:
            raise ToolTimedOut("Tool time budget exceeded")
        if proposal.tool_name == "get_experiment":
            result = load_result(proposal.run_id)
            if result is None:
                raise ToolNotFound("Experiment not found")
        else:
            def execute(config=proposal.config):
                result = run_experiment(config)
                if monotonic() >= deadline:
                    raise ToolTimedOut("Tool time budget exceeded after execution")
                if result.status != "completed" or not result.validation.valid:
                    raise ToolExecutionFailed("Experiment validation failed")
                save_result(result)
                return result

            result = (conversations.execute_run(body.session_id, proposal.config, execute)
                      if body.session_id else execute())
        runs.append(result)
    return runs
