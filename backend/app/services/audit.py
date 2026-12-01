"""Allowlisted, structured audit events; never persist request or model bodies."""

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import UUID

from app.ai import errors

_logger = logging.getLogger("algoverse.audit")
_write_lock = RLock()
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


_PLANNER_CODES = frozenset({
    errors.NO_CREDENTIAL, errors.REQUEST_TIMEOUT, errors.HTTP_ERROR,
    errors.INVALID_JSON, errors.EMPTY_RESPONSE, errors.SCHEMA_INVALID,
    errors.UNKNOWN_FIELD, errors.UNKNOWN_ALGORITHM, errors.REPAIR_FAILED,
    errors.PARSE_FAILED, errors.AMBIGUOUS_INPUT, errors.UNKNOWN_TOOL,
    errors.TOOL_ARGUMENTS_INVALID,
})


def planner_error_category(code: str) -> str:
    return code if code in _PLANNER_CODES else "UNCLASSIFIED"


def _uuid(value):
    try:
        return str(UUID(str(value))) if value else None
    except (ValueError, TypeError, AttributeError):
        return None


def record_event(request_id, stage, status, *, session_id=None, run_id=None,
                 error_code=None, algorithm=None, model_version=None, prompt_version=None,
                 knowledge_version=None, algorithm_version=None, schema_version=None,
                 environment=None, duration_ms=None, planner_code=None):
    """Persist only known fields; untrusted IDs and codes are dropped."""
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "request_id": _uuid(request_id), "session_id": _uuid(session_id),
        "run_id": _uuid(run_id), "stage": stage, "status": status,
        "error_code": error_code if error_code and _CODE.fullmatch(error_code) else None,
        "algorithm": algorithm if algorithm in {
            "bubble_sort", "insertion_sort", "quick_sort", "merge_sort"} else None,
        "model_version": model_version, "prompt_version": prompt_version,
        "knowledge_version": knowledge_version, "algorithm_version": algorithm_version,
        "schema_version": schema_version,
        "environment": environment, "duration_ms": duration_ms,
    }
    if planner_code is not None:
        event["planner_code"] = planner_error_category(planner_code)
    line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    _logger.info("%s", line)
    path = os.getenv("ALGOVERSE_AUDIT_PATH")
    if path:
        destination = Path(path)
        with _write_lock:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
    return event
