from dataclasses import dataclass
from datetime import datetime


class LLMError(Exception):
    pass


class LLMConfigurationError(LLMError):
    pass


class QuotaExceeded(LLMError):
    def __init__(self, resets_at: datetime, message: str = "Daily OpenRouter quota is used up") -> None:
        super().__init__(f"{message}. Resets at {resets_at.isoformat()}")
        self.resets_at = resets_at


class RateLimitWaitExceeded(LLMError):
    def __init__(self, waited_seconds: float) -> None:
        super().__init__(
            f"Gave up waiting for the per-minute rate limit after {waited_seconds:.1f} seconds"
        )
        self.waited_seconds = waited_seconds


class ModelFailure(LLMError):
    def __init__(self, model: str, reason: str) -> None:
        super().__init__(f"{model}: {reason}")
        self.model = model
        self.reason = reason


class RetryableModelError(ModelFailure):
    def __init__(self, model: str, reason: str, retry_after: float | None = None) -> None:
        super().__init__(model, reason)
        self.retry_after = retry_after


class ModelRejected(ModelFailure):
    pass


class InputRejected(ModelRejected):
    pass


class CircuitOpen(ModelFailure):
    pass


@dataclass(frozen=True)
class FailedAttempt:
    model: str
    reason: str
    input_rejected: bool = False


class AllModelsFailed(LLMError):
    def __init__(self, failures: list[FailedAttempt]) -> None:
        summary = "; ".join(f"{failure.model}: {failure.reason}" for failure in failures)
        super().__init__(f"Every model failed. {summary or 'No model was available.'}")
        self.failures = failures

    @property
    def input_rejected(self) -> bool:
        return bool(self.failures) and all(failure.input_rejected for failure in self.failures)


class LLMStreamInterrupted(LLMError):
    def __init__(self, model: str, partial_text: str, reason: str) -> None:
        super().__init__(f"{model} stream broke after {len(partial_text)} characters: {reason}")
        self.model = model
        self.partial_text = partial_text
        self.reason = reason


class StructuredOutputError(LLMError):
    def __init__(self, reason: str, raw_text: str) -> None:
        super().__init__(f"Model output did not match the schema after a repair attempt: {reason}")
        self.reason = reason
        self.raw_text = raw_text


class EmbeddingDimensionError(LLMError):
    pass


class LocalEmbeddingFailed(LLMError):
    pass


class DecisionError(LLMError):
    def __init__(self, model: str, reason: str, requests: int) -> None:
        super().__init__(f"{model}: {reason}")
        self.model = model
        self.reason = reason
        self.requests = requests


class DecisionNotConfigured(DecisionError):
    pass


class DecisionUnavailable(DecisionError):
    pass


class DecisionTimeout(DecisionError):
    pass


class DecisionHTTPError(DecisionError):
    def __init__(self, model: str, reason: str, requests: int, status_code: int | None) -> None:
        super().__init__(model, reason, requests)
        self.status_code = status_code


class DecisionInvalidResponse(DecisionError):
    pass
