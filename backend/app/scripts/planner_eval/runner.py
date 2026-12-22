import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from app.agents.planner.catalog import PlannerCatalog
from app.agents.planner.decision import DecisionPlanner
from app.agents.planner.planner import PlanDecider, decide_plan
from app.agents.planner.schema import (
    DecisionAttempt,
    DecisionFallbackReason,
    DecisionSummary,
    PlanDecision,
)
from app.agents.rag import StructuredGateway
from app.agents.tools.registry import ToolRegistry
from app.core.config import PlannerMode, Settings
from app.llm.decisions import DecisionGateway
from app.llm.errors import (
    LLMConfigurationError,
    LLMError,
    QuotaExceeded,
    RateLimitWaitExceeded,
)
from app.llm.telemetry import LLMCallRecord, describe_error, recording_calls
from app.llm.types import ChatMessage
from app.scripts.planner_eval.dataset import (
    EvalDataset,
    EvalQuestion,
    interleaved,
    planner_catalog,
    question_history,
)
from app.scripts.planner_eval.records import (
    EvalRecord,
    append_record,
    base_record,
    completed_ids,
    final_route,
    read_records,
)
from app.scripts.planner_eval.scoring import decision_plan_route

STOPPING_ERRORS = (QuotaExceeded, RateLimitWaitExceeded, LLMConfigurationError)
RECORDED_ERRORS = (LLMError, httpx.HTTPError, ValueError)
DECISION_CALL_FAILURES: frozenset[DecisionFallbackReason] = frozenset({"timeout", "error", "invalid_response"})
MAX_FAILURES_IN_A_ROW = 3

Printer = Callable[[str], None]
RESUME_HINT = "Progress is saved; run the same command again to resume."


@dataclass
class RequestCounter:
    requests: int = 0
    records: list[LLMCallRecord] = field(default_factory=list)

    async def record_llm_call(self, record: LLMCallRecord) -> None:
        self.requests += record.requests
        self.records.append(record)


@dataclass(frozen=True)
class PlanningServices:
    settings: Settings
    structured: StructuredGateway
    decisions: DecisionGateway
    registry: ToolRegistry


@dataclass(frozen=True)
class RunOutcome:
    planned: int
    stopped_reason: str | None


class RunStopped(Exception):
    pass


class DecisionCallFailed(Exception):
    def __init__(self, summary: DecisionSummary) -> None:
        super().__init__(f"{summary.fallback_reason}: {summary.fallback_detail}")
        self.summary = summary


class FailFastDecider:
    def __init__(self, inner: DecisionPlanner) -> None:
        self._inner = inner

    async def attempt(
        self, question: str, history: Sequence[ChatMessage], catalog: PlannerCatalog
    ) -> DecisionAttempt:
        attempt = await self._inner.attempt(question, history, catalog)
        if attempt.summary.fallback_reason in DECISION_CALL_FAILURES:
            raise DecisionCallFailed(attempt.summary)
        return attempt


def decider_for(planner: PlannerMode, services: PlanningServices) -> PlanDecider | None:
    if planner == "llm":
        return None
    return FailFastDecider(DecisionPlanner(services.decisions, services.settings))


async def plan_once(question: EvalQuestion, dataset: EvalDataset, services: PlanningServices, planner: PlannerMode) -> PlanDecision:
    catalog = planner_catalog(dataset.catalogs[question.catalog], services.registry)
    return await decide_plan(
        services.structured,
        services.registry,
        question.question,
        question_history(question),
        catalog,
        services.settings.planner_history_messages,
        services.settings.planner_catalog_characters,
        decider_for(planner, services),
    )


def planned_record(
    record: EvalRecord, decision: PlanDecision, question: EvalQuestion, dataset: EvalDataset, registry: ToolRegistry
) -> EvalRecord:
    summary = decision.decision
    route = final_route(decision)
    decision_route = None
    if summary is not None and summary.agent is not None:
        decision_route = decision_plan_route(summary, question, dataset, registry)
    fell_back = summary is not None and summary.fallback_used
    return record.model_copy(
        update={
            "predicted_route": route,
            "source": decision.source,
            "decision": summary,
            "decision_route": decision_route,
            "fallback_route": route if fell_back else None,
            "planner_error": decision.planner_error,
        }
    )


async def evaluate_question(
    question: EvalQuestion, dataset: EvalDataset, services: PlanningServices, planner: PlannerMode
) -> EvalRecord:
    record = base_record(question, planner)
    counter = RequestCounter()
    started = time.perf_counter()
    try:
        with recording_calls(counter):
            decision = await plan_once(question, dataset, services, planner)
    except STOPPING_ERRORS as error:
        raise RunStopped(describe_error(error)) from error
    except DecisionCallFailed as failure:
        update = {
            "decision": failure.summary,
            "decision_failure": str(failure),
            "requests": counter.requests,
            "latency_ms": elapsed_ms(started),
        }
        return record.model_copy(update=update)
    except RECORDED_ERRORS as error:
        return record.model_copy(
            update={"error": describe_error(error), "requests": counter.requests, "latency_ms": elapsed_ms(started)}
        )
    planned = planned_record(record, decision, question, dataset, services.registry)
    return planned.model_copy(update={"requests": counter.requests, "latency_ms": elapsed_ms(started)})


def elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def pending_questions(dataset: EvalDataset, done: set[str], limit: int | None) -> list[EvalQuestion]:
    pending = [question for question in interleaved(dataset.questions) if question.id not in done]
    return pending if limit is None else pending[:limit]


async def run_evaluation(
    dataset: EvalDataset,
    services: PlanningServices,
    planner: PlannerMode,
    progress_path: Path,
    limit: int | None,
    printer: Printer = print,
) -> RunOutcome:
    done = completed_ids(read_records(progress_path))
    pending = pending_questions(dataset, done, limit)
    printer(f"{len(done)} questions already done, {len(pending)} to plan now.")
    planned = 0
    failures_in_a_row = 0
    for question in pending:
        try:
            record = await evaluate_question(question, dataset, services, planner)
        except RunStopped as stop:
            printer(f"Stopped before {question.id}: {stop}. {RESUME_HINT}")
            return RunOutcome(planned, str(stop))
        append_record(progress_path, record)
        planned += 1
        printer(f"{question.id}: {record_status(record)}, {record.requests} requests, {record.latency_ms} ms")
        failures_in_a_row = 0 if record.scored else failures_in_a_row + 1
        if failures_in_a_row >= MAX_FAILURES_IN_A_ROW:
            reason = f"{failures_in_a_row} failures in a row"
            printer(f"Stopped after {question.id}: {reason}. {RESUME_HINT}")
            return RunOutcome(planned, reason)
    return RunOutcome(planned, None)


def record_status(record: EvalRecord) -> str:
    if record.error is not None:
        return f"error, {record.error}"
    if record.decision_failure is not None:
        return f"decision call failed, {record.decision_failure}"
    return f"{record.predicted_route} (expected {record.expected_route})"
