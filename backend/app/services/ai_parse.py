"""Map member 1's planner outcome to the existing parse API contract."""

from app.ai import errors, planner
from app.schemas.models import ParseResult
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
    outcome = planner.parse(body.text, session=session, request_id=request_id)
    if outcome.status == "ok" and outcome.config is not None:
        return outcome.to_contract_result()

    code = outcome.error_code or errors.PARSE_FAILED
    if outcome.status == "needs_clarification":
        raise PlannerFailure(409, "CONTEXT_CONFLICT", code, "More information is required")
    if code == errors.REQUEST_TIMEOUT:
        raise PlannerFailure(504, "MODEL_TIMEOUT", code, "Model service timed out")
    if code in (errors.NO_CREDENTIAL, errors.HTTP_ERROR):
        raise PlannerFailure(503, "MODEL_UNAVAILABLE", code, "Model service unavailable")
    raise PlannerFailure(422, "VALIDATION_ERROR", code,
                         "Model could not produce a valid experiment configuration")
