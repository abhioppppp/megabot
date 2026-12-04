import json
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from app.llm.errors import (
    InputRejected,
    LLMConfigurationError,
    ModelRejected,
    QuotaExceeded,
    RetryableModelError,
)
from app.llm.quota import current_utc_time, next_utc_midnight

RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({408, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529})
INPUT_REJECTED_STATUS_CODES: frozenset[int] = frozenset({400, 403, 413, 422})
DAILY_LIMIT_MARKERS: tuple[str, ...] = ("per-day", "per day", "free-models-per-day")
MAX_REASON_LENGTH = 300


def parse_retry_after(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    stripped = value.strip()
    try:
        return max(float(stripped), 0.0)
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(stripped)
    except (TypeError, ValueError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=UTC)
    return max((retry_at - datetime.now(UTC)).total_seconds(), 0.0)


def describe_error_body(body: Any) -> str:
    if isinstance(body, dict):
        error = body.get("error", body)
        if isinstance(error, dict):
            message = str(error.get("message", ""))
            metadata = error.get("metadata")
            if isinstance(metadata, dict) and metadata.get("raw"):
                message = f"{message} ({metadata['raw']})"
            return message[:MAX_REASON_LENGTH] or json.dumps(error)[:MAX_REASON_LENGTH]
        return str(error)[:MAX_REASON_LENGTH]
    return str(body)[:MAX_REASON_LENGTH]


def read_json_body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return response.text


def is_daily_limit_message(reason: str) -> bool:
    lowered = reason.lower()
    return any(marker in lowered for marker in DAILY_LIMIT_MARKERS)


def raise_for_status_code(
    model: str, status_code: int, reason: str, retry_after: float | None
) -> None:
    if status_code == 401:
        raise LLMConfigurationError(f"OpenRouter rejected the API key: {reason}")
    if status_code == 402:
        raise LLMConfigurationError(f"OpenRouter reports insufficient credits: {reason}")
    if status_code == 429 and is_daily_limit_message(reason):
        raise QuotaExceeded(next_utc_midnight(current_utc_time()), f"OpenRouter daily limit reached ({reason})")
    if status_code in RETRYABLE_STATUS_CODES:
        raise RetryableModelError(model, f"HTTP {status_code}: {reason}", retry_after)
    if status_code in INPUT_REJECTED_STATUS_CODES:
        raise InputRejected(model, f"HTTP {status_code}: {reason}")
    raise ModelRejected(model, f"HTTP {status_code}: {reason}")


def raise_for_failed_response(model: str, response: httpx.Response, body: Any) -> None:
    reason = describe_error_body(body)
    retry_after = parse_retry_after(response.headers.get("Retry-After"))
    raise_for_status_code(model, response.status_code, reason, retry_after)


def raise_for_embedded_error(model: str, body: dict[str, Any]) -> None:
    error = body.get("error")
    if not isinstance(error, dict):
        return
    code = error.get("code")
    status_code = code if isinstance(code, int) else 502
    raise_for_status_code(model, status_code, describe_error_body(body), None)


def transport_failure(model: str, error: httpx.HTTPError) -> RetryableModelError:
    return RetryableModelError(model, f"{type(error).__name__}: {error}"[:MAX_REASON_LENGTH])
