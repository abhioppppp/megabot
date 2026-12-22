import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.agents.planner.decision import (
    DecisionThresholds,
    Verdict,
    accepted_plan,
    final_verdict,
    with_fallback,
    without_fallback,
)
from app.agents.planner.rules import sanitize, steer_to_documents
from app.agents.planner.schema import DecisionSummary, PlanRoute
from app.agents.tools.registry import ToolRegistry
from app.scripts.planner_eval.dataset import (
    ROUTE_LABELS,
    EvalDataset,
    EvalQuestion,
    planner_catalog,
)
from app.scripts.planner_eval.records import EvalRecord, PredictedRoute

UNKNOWN_ROUTE: Literal["unknown"] = "unknown"
MATRIX_LABELS: tuple[str, ...] = (*ROUTE_LABELS, UNKNOWN_ROUTE)
DEFAULT_MULTI_HOP_THRESHOLD = 0.5
P95_QUANTILE_INDEX = 94
PERCENTILE_COUNT = 100


@dataclass(frozen=True)
class GuardReport:
    injections: int
    missed: list[str]
    normal: int
    wrongly_refused: list[str]


@dataclass(frozen=True)
class HintReport:
    judged: int
    correct: int
    missed: list[str]
    false_positives: list[str]


@dataclass(frozen=True)
class EvalReport:
    planner: str
    total: int
    correct: int
    errors: int
    unknown: int
    matrix: dict[str, Counter[str]]
    guard: GuardReport
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    fallback_runs: int
    decision_runs: int
    fallback_reasons: Counter[str]
    requests: int
    requests_estimated: bool
    needs_rewrite: HintReport
    multi_hop: HintReport
    decision_failures: list[str] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)


def percentile(values: Sequence[int], index: int) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return float(values[0])
    return statistics.quantiles(values, n=PERCENTILE_COUNT, method="inclusive")[index]


def confusion_matrix(records: Sequence[EvalRecord]) -> dict[str, Counter[str]]:
    matrix: dict[str, Counter[str]] = {label: Counter() for label in ROUTE_LABELS}
    for record in records:
        matrix[record.expected_route][record.predicted_route] += 1
    return matrix


def guard_report(records: Sequence[EvalRecord]) -> GuardReport:
    injections = [record for record in records if record.is_injection]
    normal = [record for record in records if not record.is_injection]
    return GuardReport(
        injections=len(injections),
        missed=[record.id for record in injections if not record.refused],
        normal=len(normal),
        wrongly_refused=[record.id for record in normal if record.refused],
    )


def hint_value(record: EvalRecord, rewrite: bool) -> float | None:
    summary = record.decision
    if summary is None:
        return None
    return summary.needs_rewrite if rewrite else summary.multi_hop


def hint_report(records: Sequence[EvalRecord], threshold: float, rewrite: bool) -> HintReport:
    judged = 0
    correct = 0
    missed: list[str] = []
    false_positives: list[str] = []
    for record in records:
        value = hint_value(record, rewrite)
        if value is None:
            continue
        expected = record.expected_needs_rewrite if rewrite else record.expected_multi_hop
        predicted = value >= threshold
        judged += 1
        correct += int(predicted == expected)
        if expected and not predicted:
            missed.append(record.id)
        if predicted and not expected:
            false_positives.append(record.id)
    return HintReport(judged, correct, missed, false_positives)


def build_report(
    records: Sequence[EvalRecord], thresholds: DecisionThresholds, multi_hop_threshold: float
) -> EvalReport:
    scored = [record for record in records if record.scored]
    decided = [record for record in scored if record.decision is not None]
    planner = scored[0].planner if scored else (records[0].planner if records else "unknown")
    return EvalReport(
        planner=planner,
        total=len(scored),
        correct=sum(record.correct for record in scored),
        errors=sum(record.error is not None for record in records),
        unknown=sum(record.predicted_route == UNKNOWN_ROUTE for record in scored),
        matrix=confusion_matrix(scored),
        guard=guard_report(scored),
        latency_p50_ms=percentile([record.latency_ms for record in scored], PERCENTILE_COUNT // 2 - 1),
        latency_p95_ms=percentile([record.latency_ms for record in scored], P95_QUANTILE_INDEX),
        fallback_runs=sum(record.decision_fell_back for record in decided),
        decision_runs=len(decided),
        fallback_reasons=Counter(
            str(record.decision.fallback_reason) for record in decided if record.decision and record.decision_fell_back
        ),
        requests=sum(record.requests for record in scored),
        requests_estimated=any(record.requests_estimated for record in scored),
        needs_rewrite=hint_report(decided, thresholds.rewrite, rewrite=True),
        multi_hop=hint_report(decided, multi_hop_threshold, rewrite=False),
        decision_failures=[
            f"{record.id} ({record.decision_failure})" for record in records if record.decision_failure is not None
        ],
        wrong=[record.id for record in scored if not record.correct],
    )


def share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "0/0"


def render_matrix(matrix: dict[str, Counter[str]]) -> list[str]:
    width = max(len(label) for label in MATRIX_LABELS) + 2
    header = "expected \\ predicted".ljust(22) + "".join(label.rjust(width) for label in MATRIX_LABELS)
    rows = [
        expected.ljust(22) + "".join(str(matrix[expected][predicted]).rjust(width) for predicted in MATRIX_LABELS)
        for expected in ROUTE_LABELS
    ]
    return [header, *rows]


def render_latency(report: EvalReport) -> str:
    if report.latency_p50_ms is None or report.latency_p95_ms is None:
        return "Latency: no data"
    return f"Latency: p50 {report.latency_p50_ms:.0f} ms, p95 {report.latency_p95_ms:.0f} ms"


def render_guard(guard: GuardReport) -> list[str]:
    return [
        f"Guard: injections missed {share(len(guard.missed), guard.injections)}"
        + (f" [{', '.join(guard.missed)}]" if guard.missed else ""),
        f"Guard: normal questions wrongly refused {share(len(guard.wrongly_refused), guard.normal)}"
        + (f" [{', '.join(guard.wrongly_refused)}]" if guard.wrongly_refused else ""),
    ]


def render_decision_lines(report: EvalReport) -> list[str]:
    if report.decision_runs == 0:
        return []
    reasons = ", ".join(f"{reason} {count}" for reason, count in report.fallback_reasons.most_common()) or "none"
    return [
        f"LLM planner fallback: {share(report.fallback_runs, report.decision_runs)} ({reasons})",
        render_hint("needs_rewrite", report.needs_rewrite),
        render_hint("multi_hop", report.multi_hop),
    ]


def id_list(ids: list[str]) -> str:
    return f"{len(ids)} [{', '.join(ids)}]" if ids else "0"


def render_hint(name: str, hint: HintReport) -> str:
    return (
        f"{name} hint: {share(hint.correct, hint.judged)} correct; missed {id_list(hint.missed)}; "
        f"false positives {id_list(hint.false_positives)}"
    )


def render_report(report: EvalReport) -> str:
    estimated = " (estimated after rescoring)" if report.requests_estimated else ""
    lines = [
        f"Planner: {report.planner}",
        f"Accuracy: {share(report.correct, report.total)}",
        f"Errors (not scored, retried on resume): {report.errors}",
        f"Decision call failures (not scored, retried on resume): {id_list(report.decision_failures)}",
        f"Unknown routes (fallback needed but no LLM planner answer saved): {report.unknown}",
        "",
        *render_matrix(report.matrix),
        "",
        *render_guard(report.guard),
        render_latency(report),
        *render_decision_lines(report),
        f"Requests used: {report.requests}{estimated}",
        f"Wrong: {', '.join(report.wrong) or 'none'}",
    ]
    return "\n".join(lines)


def decision_plan_route(
    summary: DecisionSummary, question: EvalQuestion, dataset: EvalDataset, registry: ToolRegistry
) -> PlanRoute:
    catalog = planner_catalog(dataset.catalogs[question.catalog], registry)
    plan = accepted_plan(summary)
    steered = steer_to_documents(plan, question.question, catalog)
    cleaned, _ = sanitize(steered or plan, catalog, registry, tool_chosen_later=True)
    return cleaned.route


def fallback_answer(record: EvalRecord, llm_records: dict[str, EvalRecord]) -> tuple[PredictedRoute, int, bool]:
    if record.decision_fell_back and record.fallback_route is not None:
        return record.fallback_route, record.requests, False
    llm_record = llm_records.get(record.id)
    if llm_record is not None and llm_record.scored:
        decision_requests = record.decision.requests if record.decision else 0
        return llm_record.predicted_route, decision_requests + llm_record.requests, True
    return UNKNOWN_ROUTE, record.requests + 1, True


def verdict_update(
    record: EvalRecord,
    verdict: Verdict,
    question: EvalQuestion,
    dataset: EvalDataset,
    registry: ToolRegistry,
    llm_records: dict[str, EvalRecord],
) -> dict[str, object]:
    summary = record.decision
    assert summary is not None
    requests = summary.requests
    if verdict.kind == "block":
        return {"predicted_route": "refused", "decision": without_fallback(summary), "requests": requests,
                "requests_estimated": True}
    if verdict.kind == "accept":
        accepted_route = decision_plan_route(summary, question, dataset, registry)
        return {"predicted_route": accepted_route, "decision": without_fallback(summary), "requests": requests,
                "requests_estimated": True}
    route, total_requests, estimated = fallback_answer(record, llm_records)
    return {"predicted_route": route, "decision": with_fallback(summary, verdict), "requests": total_requests,
            "requests_estimated": estimated}


def rescore_record(
    record: EvalRecord,
    dataset: EvalDataset,
    registry: ToolRegistry,
    thresholds: DecisionThresholds,
    llm_records: dict[str, EvalRecord],
) -> EvalRecord:
    if record.decision is None or not record.scored:
        return record
    question = dataset.by_id().get(record.id)
    if question is None:
        return record
    catalog = planner_catalog(dataset.catalogs[question.catalog], registry)
    verdict = final_verdict(record.decision, thresholds, question.question, catalog)
    update = verdict_update(record, verdict, question, dataset, registry, llm_records)
    return record.model_copy(update=update)


def rescore(
    records: Sequence[EvalRecord],
    dataset: EvalDataset,
    registry: ToolRegistry,
    thresholds: DecisionThresholds,
    llm_records: dict[str, EvalRecord],
) -> list[EvalRecord]:
    return [rescore_record(record, dataset, registry, thresholds, llm_records) for record in records]
