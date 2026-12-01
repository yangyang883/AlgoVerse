import logging
import platform
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.ai import errors as ai_errors
from app.ai.chat import from_rag_answer
from app.ai.explanation import build_explanation
from app.ai.prompts import PROMPT_VERSION
from app.db.experiments import dispose_database, load_result, save_result
from app.engine.registry import CAPABILITIES
from app.schemas.models import (
    APIError,
    APIResponse,
    ChatRequest,
    ChatResult,
    CompareRequest,
    CompareResult,
    ConversationRevisionRequest,
    ConversationStartRequest,
    ConversationState,
    EvidencePlan,
    EvidenceReport,
    ExperimentConfig,
    ExperimentPlanRequest,
    ExperimentResult,
    ParseRequest,
    ParseResult,
    ReportResult,
    ToolExecuteRequest,
    ToolExecuteResult,
)
from app.services.ai_parse import PlannerFailure, parse_with_qwen
from app.services.audit import planner_error_category, record_event
from app.services.chat import retrieve_knowledge
from app.services.comparison import ComparisonConflict, ComparisonMissing, compare_persisted
from app.services.conversation import (
    ConversationCapacity,
    ExpiredConversation,
    InvalidRevision,
    MissingConversation,
    RunConfigConflict,
    conversations,
)
from app.services.evidence_lab import create_plan, execute_plan, load_report
from app.services.experiment import run_experiment
from app.services.tool_orchestration import (
    ToolConflict,
    ToolExecutionFailed,
    ToolNotFound,
    ToolRejected,
    ToolTimedOut,
    execute_tools,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    dispose_database()


app = FastAPI(title="AlgoVerse API", version="0.1.0", lifespan=lifespan)
logger = logging.getLogger(__name__)
ERROR_RESPONSES = {status: {"model": APIResponse[dict]} for status in (404, 409, 422, 500, 503, 504)}


def request_id(request: Request) -> str:
    if not hasattr(request.state, "request_id"):
        request.state.request_id = str(uuid4())
    return request.state.request_id


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    identifier = request_id(request)
    started = perf_counter()
    record_event(identifier, "request", "started")
    try:
        response = await call_next(request)
    except Exception:
        record_event(identifier, "response", "failed", error_code="INTERNAL_ERROR",
                     duration_ms=round((perf_counter() - started) * 1000, 3))
        raise
    response.headers["X-Request-ID"] = request.state.request_id
    record_event(identifier, "response", "completed" if response.status_code < 400 else "failed",
                 duration_ms=round((perf_counter() - started) * 1000, 3))
    return response


def error_response(request: Request, status: int, code: str, message: str, details=None):
    return JSONResponse(status_code=status, content=APIResponse(
        error=APIError(code=code, message=message, details=details),
        request_id=request_id(request),
    ).model_dump(mode="json"), headers={"X-Request-ID": request_id(request)})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    record_event(request_id(request), "schema_validation", "failed", error_code="VALIDATION_ERROR")
    return error_response(request, 422, "VALIDATION_ERROR", "Invalid request",
                          {"errors": jsonable_encoder(exc.errors())})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    codes = {404: "NOT_FOUND", 409: "CONTEXT_CONFLICT", 422: "VALIDATION_ERROR",
             503: "MODEL_UNAVAILABLE", 504: "MODEL_TIMEOUT"}
    return error_response(request, exc.status_code, codes.get(exc.status_code, "HTTP_ERROR"),
                          str(exc.detail))


@app.exception_handler(Exception)
async def internal_error(request: Request, exc: Exception):
    logger.error("request %s failed: %s", request_id(request), type(exc).__name__)
    return error_response(request, 500, "INTERNAL_ERROR", "Internal server error")


@app.exception_handler(MissingConversation)
async def missing_conversation(request: Request, exc: MissingConversation):
    return error_response(request, 409, "CONTEXT_CONFLICT", "Conversation context is missing")


@app.exception_handler(ExpiredConversation)
async def expired_conversation(request: Request, exc: ExpiredConversation):
    return error_response(request, 409, "SESSION_EXPIRED", "Conversation has expired")


@app.exception_handler(ConversationCapacity)
async def session_capacity(request: Request, exc: ConversationCapacity):
    return error_response(request, 503, "SESSION_CAPACITY", "Conversation capacity reached")


@app.exception_handler(InvalidRevision)
async def invalid_revision(request: Request, exc: InvalidRevision):
    return error_response(request, 422, "VALIDATION_ERROR", str(exc))


@app.exception_handler(RunConfigConflict)
async def run_config_conflict(request: Request, exc: RunConfigConflict):
    return error_response(request, 409, "CONFIG_CONFLICT", str(exc))


@app.exception_handler(PlannerFailure)
async def planner_failure(request: Request, exc: PlannerFailure):
    category = planner_error_category(exc.provider_code)
    logger.warning("request %s provider failed: %s", request_id(request), category)
    record_event(request_id(request), "planner", "failed", error_code=exc.code, planner_code=category)
    return error_response(request, exc.status, exc.code, exc.message)


@app.exception_handler(ToolRejected)
async def tool_rejected(request: Request, exc: ToolRejected):
    record_event(request_id(request), "tool_validation", "rejected", error_code="TOOL_REJECTED")
    return error_response(request, 422, "TOOL_REJECTED", str(exc))


@app.exception_handler(ToolConflict)
async def tool_conflict(request: Request, exc: ToolConflict):
    record_event(request_id(request), "tool_validation", "rejected", error_code="TOOL_CONFLICT")
    return error_response(request, 409, "TOOL_CONFLICT", str(exc))


@app.exception_handler(ToolTimedOut)
async def tool_timeout(request: Request, exc: ToolTimedOut):
    record_event(request_id(request), "tool_execution", "timed_out", error_code="TOOL_TIMEOUT")
    return error_response(request, 504, "TOOL_TIMEOUT", str(exc))


@app.exception_handler(ToolNotFound)
async def tool_not_found(request: Request, exc: ToolNotFound):
    return error_response(request, 404, "NOT_FOUND", str(exc))


@app.exception_handler(ToolExecutionFailed)
async def tool_execution_failed(request: Request, exc: ToolExecutionFailed):
    record_event(request_id(request), "tool_execution", "failed", error_code="EXECUTION_FAILED")
    return error_response(request, 500, "EXECUTION_FAILED", str(exc))


@app.exception_handler(ComparisonMissing)
async def comparison_missing(request: Request, exc: ComparisonMissing):
    return error_response(request, 404, "NOT_FOUND", str(exc))


@app.exception_handler(ComparisonConflict)
async def comparison_conflict(request: Request, exc: ComparisonConflict):
    return error_response(request, 409, "COMPARISON_CONFLICT", str(exc))


@app.get("/api/v1/health", response_model=APIResponse[dict])
def health(request: Request):
    return APIResponse(data={"status": "ok"}, request_id=request_id(request))


@app.get("/api/v1/algorithms", response_model=APIResponse[list])
def algorithms(request: Request):
    return APIResponse(data=CAPABILITIES, request_id=request_id(request))


@app.post("/api/v1/evidence/plans", response_model=APIResponse[EvidencePlan], responses=ERROR_RESPONSES)
def post_evidence_plan(request: Request, body: ExperimentPlanRequest):
    try:
        plan = create_plan(body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return APIResponse(data=plan, request_id=request_id(request))


@app.post("/api/v1/evidence/plans/{plan_id}/run", response_model=APIResponse[EvidenceReport], responses=ERROR_RESPONSES)
def run_evidence_plan(request: Request, plan_id: str):
    try:
        report = execute_plan(plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if report is None:
        raise HTTPException(status_code=404, detail="Evidence plan not found")
    return APIResponse(data=report, request_id=request_id(request))


@app.get("/api/v1/evidence/reports/{evidence_id}", response_model=APIResponse[EvidenceReport], responses=ERROR_RESPONSES)
def get_evidence_report(request: Request, evidence_id: str):
    report = load_report(evidence_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Evidence report not found")
    return APIResponse(data=report, request_id=request_id(request))


@app.post("/api/v1/experiments/run", response_model=APIResponse[ExperimentResult],
          responses=ERROR_RESPONSES)
def run(request: Request, config: ExperimentConfig):
    x_session_id = request.headers.get("X-Session-ID")

    def execute():
        try:
            result = run_experiment(config)
        except Exception:
            record_event(request_id(request), "execution", "failed", session_id=x_session_id,
                         error_code="EXECUTION_FAILED", algorithm=config.algorithm)
            raise
        try:
            save_result(result)
        except Exception:
            record_event(request_id(request), "persistence", "failed",
                         session_id=x_session_id, error_code="STORAGE_FAILED",
                         algorithm=config.algorithm, schema_version=config.schema_version)
            raise
        record_event(request_id(request), "persistence", "completed",
                     session_id=x_session_id, run_id=result.run_id, algorithm=config.algorithm)
        return result

    result = conversations.execute_run(x_session_id, config, execute) if x_session_id else execute()
    record_event(request_id(request), "execution", "completed" if result.validation.valid else "failed",
                 session_id=x_session_id, run_id=result.run_id, algorithm=config.algorithm,
                 error_code=None if result.validation.valid else "RESULT_VALIDATION_FAILED",
                 algorithm_version=f"{config.algorithm}:v1", schema_version=config.schema_version,
                 environment={"python": platform.python_version(), "system": platform.system(),
                              "timer": "time.perf_counter", "execution_mode": "in_process"})
    return APIResponse(data=result, request_id=request_id(request))


@app.post("/api/v1/tools/execute", response_model=APIResponse[ToolExecuteResult],
          responses=ERROR_RESPONSES)
def execute_tool_plan(request: Request, body: ToolExecuteRequest):
    runs = execute_tools(body, request_id(request))
    return APIResponse(data=ToolExecuteResult(runs=runs), request_id=request_id(request))


@app.post("/api/v1/conversations", response_model=APIResponse[ConversationState],
          responses=ERROR_RESPONSES)
def start_conversation(request: Request, body: ConversationStartRequest):
    return APIResponse(data=conversations.start(body.config), request_id=request_id(request))


@app.get("/api/v1/conversations/{session_id}", response_model=APIResponse[ConversationState],
         responses=ERROR_RESPONSES)
def get_conversation(request: Request, session_id: str):
    return APIResponse(data=conversations.get(session_id), request_id=request_id(request))


@app.post("/api/v1/conversations/{session_id}/revise",
          response_model=APIResponse[ConversationState], responses=ERROR_RESPONSES)
def revise_conversation(request: Request, session_id: str, body: ConversationRevisionRequest):
    return APIResponse(data=conversations.revise(session_id, body.changes),
                       request_id=request_id(request))


def not_implemented(request: Request):
    return JSONResponse(status_code=501, content=APIResponse(
        error=APIError(code="NOT_IMPLEMENTED", message="Scheduled for D2-D12"),
        request_id=request_id(request),
    ).model_dump(mode="json"))


@app.post("/api/v1/chat", response_model=APIResponse[ChatResult], responses=ERROR_RESPONSES)
def chat(request: Request, body: ChatRequest):
    if not body.session_id:
        raise MissingConversation
    state = conversations.get(body.session_id)
    try:
        evidence = retrieve_knowledge(body.message)
    except ai_errors.AIError as exc:
        logger.warning("request %s knowledge retrieval failed: %s", request_id(request), exc.code)
        record_event(request_id(request), "retrieval", "failed", session_id=body.session_id,
                     error_code="MODEL_UNAVAILABLE")
        raise HTTPException(status_code=503, detail="Knowledge retrieval unavailable") from exc
    versions = {item.get("version") for item in evidence.sources}
    record_event(request_id(request), "retrieval", "completed", session_id=state.session_id,
                 knowledge_version=next(iter(versions)) if len(versions) == 1 else None)
    cited = from_rag_answer(evidence)
    return APIResponse(data=ChatResult(
        session_id=state.session_id, answer=cited.answer,
        sources=cited.source_ids, state=state,
    ), request_id=request_id(request))


@app.post("/api/v1/experiments/parse", response_model=APIResponse[ParseResult],
          responses=ERROR_RESPONSES)
def parse(request: Request, body: ParseRequest):
    provider = getattr(app.state, "parse_provider", None)
    try:
        candidate = provider(body) if provider is not None else parse_with_qwen(body, request_id(request))
        parsed = ParseResult.model_validate(candidate)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Model service timed out") from exc
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail="Model service unavailable") from exc
    except ValidationError as exc:
        record_event(request_id(request), "parse_result_validation", "failed",
                     error_code="VALIDATION_ERROR", planner_code=ai_errors.SCHEMA_INVALID)
        details = {"errors": jsonable_encoder(exc.errors(include_input=False, include_context=False))}
        return error_response(request, 422, "VALIDATION_ERROR", "Model returned invalid configuration", details)
    if parsed.suggested_changes is not None and body.session_id:
        return APIResponse(data=parsed.model_copy(update={"session_id": body.session_id}),
                           request_id=request_id(request))
    state = (conversations.accept_parse(body.session_id, parsed.config, body.confirmed_changes)
             if body.session_id else conversations.start(parsed.config))
    parsed = parsed.model_copy(update={"session_id": state.session_id, "config": state.last_config})
    parsed = parsed.model_copy(update={"tool_proposals": [
        proposal for proposal in parsed.tool_proposals if proposal.config == state.last_config
    ]})
    record_event(request_id(request), "planner", "completed", session_id=state.session_id,
                 algorithm=state.current_algorithm,
                 prompt_version=PROMPT_VERSION if parsed.source == "qwen" else None,
                 schema_version=state.last_config.schema_version)
    return APIResponse(data=parsed, request_id=request_id(request))


@app.post("/api/v1/experiments/compare", response_model=APIResponse[CompareResult],
          response_model_exclude_unset=True,
          responses=ERROR_RESPONSES)
def compare(request: Request, body: CompareRequest):
    try:
        result = compare_persisted(body.run_ids, body.mode)
    except ComparisonConflict as exc:
        if "mode" not in body.model_fields_set:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        raise
    if "mode" not in body.model_fields_set:
        result = CompareResult(runs=result.runs, same_input=result.same_input)
    record_event(request_id(request), "comparison", "completed")
    return APIResponse(data=result, request_id=request_id(request))


@app.get("/api/v1/experiments/{run_id}", response_model=APIResponse[ExperimentResult],
         responses=ERROR_RESPONSES)
def get_experiment(request: Request, run_id: str):
    result = load_result(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    record_event(request_id(request), "persistence_lookup", "completed", run_id=result.run_id,
                 algorithm=result.config.algorithm)
    return APIResponse(data=result, request_id=request_id(request))


@app.get("/api/v1/experiments/{run_id}/report", response_model=APIResponse[ReportResult])
def get_report(request: Request, run_id: str):
    result = get_experiment(request, run_id).data
    report = build_explanation(result, environment={
        "source": "See persisted execution metadata when comparing elapsed_ms",
    }).to_report(result)
    return APIResponse(data=report, request_id=request_id(request))
