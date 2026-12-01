"""Map member 1's planner outcome to the existing parse API contract."""

from app.ai import errors, planner, tools
from app.ai.session import suggest_revision
from app.schemas.models import ExperimentConfig, ParseResult, ToolProposal
from app.services.conversation import conversations


class PlannerFailure(Exception):
    def __init__(self, status: int, code: str, provider_code: str, message: str):
        self.status = status
        self.code = code
        self.provider_code = provider_code
        self.message = message


def parse_with_qwen(body, request_id: str) -> ParseResult:
    session = None
    if body.session_id:
        state = conversations.get(body.session_id)
        session = {"current_algorithm": state.current_algorithm,
                   "last_valid_config": state.last_config.model_dump(mode="json")}
        if not body.confirmed_changes:
            revision = suggest_revision(body.text, last_config=state.last_config, last_run_id=state.last_run_id)
            if revision.changes:
                return ParseResult(config=state.last_config, source="manual",
                                   suggested_changes=revision.changes)
    outcome = planner.parse(body.text, session=session, request_id=request_id)
    if outcome.status == "ok" and outcome.config is not None:
        parsed = outcome.to_contract_result()
        try:
            suggestions = tools.validate_suggestions(outcome.tool_suggestions)
        except errors.AIError as exc:
            raise PlannerFailure(422, "VALIDATION_ERROR", exc.code, "Invalid tool suggestion") from exc
        for item in suggestions:
            if item.tool != "run_registered_algorithm":
                continue
            args = item.arguments
            try:
                config = ExperimentConfig.model_validate(args.get("config", outcome.config))
            except ValueError as exc:
                raise PlannerFailure(422, "VALIDATION_ERROR", errors.TOOL_ARGUMENTS_INVALID,
                                     "Model suggested an invalid tool configuration") from exc
            if config != outcome.config or args.get("algorithm", config.algorithm) != config.algorithm:
                raise PlannerFailure(422, "VALIDATION_ERROR", errors.TOOL_ARGUMENTS_INVALID,
                                     "Tool configuration differs from the experiment proposal")
            parsed.tool_proposals.append(ToolProposal(tool_name="run_experiment", config=config))
        return parsed

    code = outcome.error_code or errors.PARSE_FAILED
    if outcome.status == "needs_clarification":
        raise PlannerFailure(409, "CONTEXT_CONFLICT", code, "More information is required")
    if code == errors.REQUEST_TIMEOUT:
        raise PlannerFailure(504, "MODEL_TIMEOUT", code, "Model service timed out")
    if code in (errors.NO_CREDENTIAL, errors.HTTP_ERROR):
        raise PlannerFailure(503, "MODEL_UNAVAILABLE", code, "Model service unavailable")
    raise PlannerFailure(422, "VALIDATION_ERROR", code,
                         "Model could not produce a valid experiment configuration")
