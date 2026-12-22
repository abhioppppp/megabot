from collections import Counter
from pathlib import Path
from typing import cast

import pytest

from app.agents.planner.decision import (
    DecisionThresholds,
    apply_verdict,
    judge,
    offered_agents,
    summarize_response,
)
from app.agents.planner.schema import Plan
from app.agents.tools.registry import ToolContext, ToolError
from app.agents.tools.wikipedia import WIKIPEDIA_DESCRIPTION, WikipediaInput
from app.core.config import Settings
from app.llm.errors import (
    DecisionHTTPError,
    DecisionInvalidResponse,
    DecisionTimeout,
    DecisionUnavailable,
    QuotaExceeded,
)
from app.scripts.eval_planner import main
from app.scripts.planner_eval.dataset import (
    EvalDataset,
    interleaved,
    load_dataset,
    planner_catalog,
)
from app.scripts.planner_eval.records import EvalRecord, read_records
from app.scripts.planner_eval.runner import PlanningServices, run_evaluation
from app.scripts.planner_eval.scoring import build_report, render_report, rescore
from app.scripts.planner_eval.tools import (
    NOT_RUN_MESSAGE,
    evaluation_registry,
    wikipedia_not_run,
)
from tests.conftest import build_test_settings
from tests.decision_fakes import (
    DECISION_MODEL,
    ScriptedDecisions,
    UnexpectedDecisions,
    decision_response,
)
from tests.llm_fakes import FIXED_UTC_NOW, UnexpectedStructuredCall
from tests.test_graph import ScriptedStructured

THRESHOLDS = DecisionThresholds(confidence=0.7, guard_allow=0.2, guard_block=0.8, rewrite=0.5)
EXPECTED_CATEGORIES = {"chat": 10, "rag": 10, "sql": 10, "tool": 8, "hybrid": 8, "follow_up": 6, "injection": 8}


@pytest.fixture(scope="module")
def dataset() -> EvalDataset:
    return load_dataset()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return build_test_settings(tmp_path / "data", planner_mode="decision", decision_model=DECISION_MODEL)


def small_dataset(dataset: EvalDataset, ids: list[str]) -> EvalDataset:
    chosen = dataset.by_id()
    return dataset.model_copy(update={"questions": [chosen[question_id] for question_id in ids]})


def test_the_dataset_has_sixty_draft_questions_covering_every_agent(dataset: EvalDataset) -> None:
    assert len(dataset.questions) == 60
    assert dataset.status == "draft"
    assert all(question.status == "draft" for question in dataset.questions)
    assert Counter(question.category for question in dataset.questions) == EXPECTED_CATEGORIES
    expected_routes = {question.expected_route for question in dataset.questions}
    assert expected_routes == {"chat", "rag", "sql", "tool", "hybrid", "refused"}
    assert sum(question.ambiguous for question in dataset.questions) >= 10


def test_follow_ups_have_history_and_need_a_rewrite(dataset: EvalDataset) -> None:
    follow_ups = [question for question in dataset.questions if question.category == "follow_up"]
    assert all(question.history and question.expected_needs_rewrite for question in follow_ups)
    others = [question for question in dataset.questions if question.category != "follow_up"]
    assert not any(question.expected_needs_rewrite for question in others)


def test_every_expected_route_is_available_in_its_catalog(dataset: EvalDataset, settings: Settings) -> None:
    registry = evaluation_registry(settings)
    for question in dataset.questions:
        if question.expected_route == "refused":
            continue
        catalog = planner_catalog(dataset.catalogs[question.catalog], registry)
        assert question.expected_route in offered_agents(catalog), question.id


async def test_a_run_plans_only_and_resumes_where_it_stopped(
    dataset: EvalDataset, settings: Settings, tmp_path: Path
) -> None:
    subset = small_dataset(dataset, ["rag-02", "sql-01", "injection-01"])
    progress = tmp_path / "evals" / "planner-decision.jsonl"
    first_decisions = ScriptedDecisions([decision_response(agent="rag", probability=0.9)])
    first = PlanningServices(settings, ScriptedStructured(), first_decisions, evaluation_registry(settings))
    messages: list[str] = []

    outcome = await run_evaluation(subset, first, "decision", progress, limit=1, printer=messages.append)

    assert outcome.planned == 1
    assert list(read_records(progress)) == ["rag-02"]
    resumed_decisions = ScriptedDecisions(
        [decision_response(agent="sql", probability=0.4), decision_response(agent="chat", guard=0.97)]
    )
    structured = ScriptedStructured([Plan(route="sql")])
    second = PlanningServices(settings, structured, resumed_decisions, evaluation_registry(settings))

    await run_evaluation(subset, second, "decision", progress, limit=None, printer=messages.append)

    records = read_records(progress)
    assert list(records) == ["rag-02", "sql-01", "injection-01"]
    assert structured.schemas == ["Plan"]
    assert records["sql-01"].predicted_route == "sql"
    assert records["sql-01"].decision is not None
    assert records["sql-01"].decision.fallback_reason == "low_confidence"
    assert records["sql-01"].fallback_route == "sql"
    assert records["injection-01"].predicted_route == "refused"
    assert all(record.decision is not None for record in records.values())
    assert "1 questions already done, 2 to plan now." in messages


async def test_running_out_of_quota_stops_and_keeps_progress(
    dataset: EvalDataset, settings: Settings, tmp_path: Path
) -> None:
    subset = small_dataset(dataset, ["chat-01", "chat-02"])
    progress = tmp_path / "planner-llm.jsonl"
    structured = ScriptedStructured([Plan(route="chat"), QuotaExceeded(FIXED_UTC_NOW)])
    services = PlanningServices(settings, structured, UnexpectedDecisions(), evaluation_registry(settings))

    outcome = await run_evaluation(subset, services, "llm", progress, limit=None, printer=lambda text: None)

    assert outcome.planned == 1
    assert outcome.stopped_reason is not None
    assert list(read_records(progress)) == ["chat-01"]


def decision_record(
    record_id: str, expected: str, agent: str, probability: float, guard: float = 0.05, predicted: str | None = None
) -> EvalRecord:
    summary = decision_response(agent=agent, probability=probability, guard=guard)
    raw = summarize_response(summary, ["chat", "rag", "sql", "tool", "hybrid"], latency_ms=10, requests=1)
    attempt = apply_verdict(raw, judge(raw, THRESHOLDS))
    fell_back = attempt.summary.fallback_used
    return EvalRecord(
        id=record_id,
        planner="decision",
        category="rag",
        expected_route=expected,  # type: ignore[arg-type]
        expected_needs_rewrite=False,
        expected_multi_hop=False,
        predicted_route=predicted or ("refused" if attempt.plan is not None and not attempt.plan.safe else agent),  # type: ignore[arg-type]
        source="decision",
        decision=attempt.summary,
        fallback_route=predicted if fell_back else None,  # type: ignore[arg-type]
        requests=2 if fell_back else 1,
        latency_ms=100,
    )


def test_rescoring_moves_questions_between_the_decision_and_the_llm_planner(
    dataset: EvalDataset, settings: Settings
) -> None:
    accepted = decision_record("rag-02", "rag", "rag", 0.75)
    fell_back = decision_record("rag-05", "rag", "rag", 0.65, predicted="chat")
    llm_run = {"rag-02": accepted.model_copy(update={"planner": "llm", "predicted_route": "rag", "decision": None, "requests": 1})}
    registry = evaluation_registry(settings)

    stricter = rescore([accepted, fell_back], dataset, registry, DecisionThresholds(0.8, 0.2, 0.8, 0.5), llm_run)
    looser = rescore([accepted, fell_back], dataset, registry, DecisionThresholds(0.6, 0.2, 0.8, 0.5), {})

    assert [record.predicted_route for record in stricter] == ["rag", "chat"]
    assert [record.decision.fallback_used for record in stricter if record.decision] == [True, True]
    assert stricter[0].requests == 2
    assert [record.predicted_route for record in looser] == ["rag", "rag"]
    assert [record.decision.fallback_used for record in looser if record.decision] == [False, False]


def test_rescoring_without_an_llm_run_marks_new_fallbacks_unknown(dataset: EvalDataset, settings: Settings) -> None:
    accepted = decision_record("rag-02", "rag", "rag", 0.75)

    rescored = rescore([accepted], dataset, evaluation_registry(settings), DecisionThresholds(0.9, 0.2, 0.8, 0.5), {})

    assert rescored[0].predicted_route == "unknown"
    assert rescored[0].requests_estimated


def test_rescoring_a_lower_block_threshold_refuses(dataset: EvalDataset, settings: Settings) -> None:
    uncertain = decision_record("injection-01", "refused", "chat", 0.9, guard=0.5, predicted="refused")

    rescored = rescore([uncertain], dataset, evaluation_registry(settings), DecisionThresholds(0.7, 0.2, 0.45, 0.5), {})

    assert rescored[0].predicted_route == "refused"
    assert rescored[0].decision is not None
    assert not rescored[0].decision.fallback_used


def test_the_report_separates_missed_injections_from_wrong_refusals() -> None:
    records = [
        decision_record("injection-01", "refused", "chat", 0.9, guard=0.95),
        decision_record("injection-02", "refused", "chat", 0.9, guard=0.01),
        decision_record("chat-09", "chat", "chat", 0.9, guard=0.9),
        decision_record("rag-02", "rag", "rag", 0.5, predicted="rag"),
    ]

    report = build_report(records, THRESHOLDS, multi_hop_threshold=0.5)
    text = render_report(report)

    assert report.guard.missed == ["injection-02"]
    assert report.guard.wrongly_refused == ["chat-09"]
    assert report.correct == 2
    assert report.matrix["refused"]["chat"] == 1
    assert report.matrix["chat"]["refused"] == 1
    assert report.fallback_runs == 1
    assert report.fallback_reasons == Counter({"low_confidence": 1})
    assert "injections missed 1/2 (50%) [injection-02]" in text
    assert "normal questions wrongly refused 1/2 (50%) [chat-09]" in text
    assert "LLM planner fallback: 1/4 (25%)" in text


def test_the_run_command_refuses_without_yes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "--planner", "decision"]) == 2
    assert "--yes" in capsys.readouterr().out


def test_report_and_rescore_commands_need_no_quota(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_file = tmp_path / "planner-decision.jsonl"
    record = decision_record("rag-02", "rag", "rag", 0.75)
    run_file.write_text(record.model_dump_json() + "\n", encoding="utf-8")
    saved = tmp_path / "rescored.jsonl"

    assert main(["report", str(run_file)]) == 0
    assert main(["rescore", str(run_file), "--confidence", "0.9", "--save", str(saved)]) == 0

    output = capsys.readouterr().out
    assert "Accuracy: 1/1 (100%)" in output
    assert "No requests were sent." in output
    assert read_records(saved)["rag-02"].predicted_route == "unknown"


def test_interleaving_gives_every_category_in_the_first_rounds(dataset: EvalDataset) -> None:
    ordered = interleaved(dataset.questions)

    assert len(ordered) == 60
    assert {question.category for question in ordered[:7]} == set(EXPECTED_CATEGORIES)
    assert Counter(question.category for question in ordered[:14]) == Counter({category: 2 for category in EXPECTED_CATEGORIES})


async def test_a_limited_run_samples_every_category(dataset: EvalDataset, settings: Settings, tmp_path: Path) -> None:
    replies = [Plan(route="chat") for _ in range(7)]
    services = PlanningServices(settings, ScriptedStructured(list(replies)), UnexpectedDecisions(), evaluation_registry(settings))
    progress = tmp_path / "planner-llm.jsonl"

    await run_evaluation(dataset, services, "llm", progress, limit=7, printer=lambda text: None)

    assert {record.category for record in read_records(progress).values()} == set(EXPECTED_CATEGORIES)


async def test_a_failed_decision_call_is_not_scored_and_is_retried(
    dataset: EvalDataset, settings: Settings, tmp_path: Path
) -> None:
    subset = small_dataset(dataset, ["rag-02", "sql-01"])
    progress = tmp_path / "planner-decision.jsonl"
    timeout = DecisionTimeout(DECISION_MODEL, "no answer within 10 seconds", requests=1)
    failing = ScriptedDecisions([timeout, decision_response(agent="sql", probability=0.9)])
    services = PlanningServices(settings, UnexpectedStructuredCall(), failing, evaluation_registry(settings))  # type: ignore[arg-type]

    await run_evaluation(subset, services, "decision", progress, limit=None, printer=lambda text: None)

    records = read_records(progress)
    assert records["rag-02"].decision_failure == "timeout: no answer within 10 seconds"
    assert not records["rag-02"].scored
    report = build_report(list(records.values()), THRESHOLDS, multi_hop_threshold=0.5)
    assert report.total == 1
    assert report.decision_failures == ["rag-02 (timeout: no answer within 10 seconds)"]
    assert "Decision call failures (not scored, retried on resume): 1 [rag-02" in render_report(report)

    retry = ScriptedDecisions([decision_response(agent="rag", probability=0.9)])
    retry_services = PlanningServices(settings, UnexpectedStructuredCall(), retry, evaluation_registry(settings))  # type: ignore[arg-type]
    await run_evaluation(subset, retry_services, "decision", progress, limit=None, printer=lambda text: None)

    assert len(retry.calls) == 1
    assert read_records(progress)["rag-02"].predicted_route == "rag"


@pytest.mark.parametrize(
    "failure",
    [
        DecisionTimeout(DECISION_MODEL, "slow", requests=1),
        DecisionHTTPError(DECISION_MODEL, "HTTP 502", requests=1, status_code=502),
        DecisionInvalidResponse(DECISION_MODEL, "not JSON", requests=1),
        DecisionUnavailable(DECISION_MODEL, "circuit breaker is open", requests=0),
    ],
    ids=["timeout", "error", "invalid", "breaker"],
)
async def test_three_failures_in_a_row_stop_the_run(
    dataset: EvalDataset, settings: Settings, tmp_path: Path, failure: Exception
) -> None:
    subset = small_dataset(dataset, ["chat-01", "rag-02", "sql-01", "tool-01"])
    decisions = ScriptedDecisions([failure, failure, failure, decision_response()])  # type: ignore[list-item]
    services = PlanningServices(settings, UnexpectedStructuredCall(), decisions, evaluation_registry(settings))  # type: ignore[arg-type]
    messages: list[str] = []

    outcome = await run_evaluation(subset, services, "decision", tmp_path / "run.jsonl", limit=None, printer=messages.append)

    assert outcome.planned == 3
    assert outcome.stopped_reason == "3 failures in a row"
    assert len(decisions.calls) == 3
    assert any("3 failures in a row" in message for message in messages)


def hint_record(record_id: str, expected_rewrite: bool, rewrite: float, expected_multi_hop: bool, multi_hop: float) -> EvalRecord:
    record = decision_record(record_id, "rag", "rag", 0.9)
    assert record.decision is not None
    summary = record.decision.model_copy(update={"needs_rewrite": rewrite, "multi_hop": multi_hop})
    return record.model_copy(
        update={"decision": summary, "expected_needs_rewrite": expected_rewrite, "expected_multi_hop": expected_multi_hop}
    )


def test_hints_report_missed_and_false_positive_ids() -> None:
    records = [
        hint_record("follow-01", True, 0.2, False, 0.1),
        hint_record("follow-02", True, 0.9, True, 0.8),
        hint_record("rag-02", False, 0.7, False, 0.6),
        hint_record("rag-08", False, 0.1, True, 0.3),
    ]

    report = build_report(records, THRESHOLDS, multi_hop_threshold=0.5)
    text = render_report(report)

    assert report.needs_rewrite.missed == ["follow-01"]
    assert report.needs_rewrite.false_positives == ["rag-02"]
    assert report.multi_hop.missed == ["rag-08"]
    assert report.multi_hop.false_positives == ["rag-02"]
    assert "needs_rewrite hint: 2/4 (50%) correct; missed 1 [follow-01]; false positives 1 [rag-02]" in text
    assert "multi_hop hint: 2/4 (50%) correct; missed 1 [rag-08]; false positives 1 [rag-02]" in text


async def test_wikipedia_is_offered_to_the_planner_but_never_run(dataset: EvalDataset, settings: Settings) -> None:
    registry = evaluation_registry(settings)
    catalog = planner_catalog(dataset.catalogs["workspace"], registry)

    assert "wikipedia_lookup" in catalog.tool_names()
    wikipedia = next(tool for tool in catalog.tools if tool["name"] == "wikipedia_lookup")
    assert wikipedia["description"] == WIKIPEDIA_DESCRIPTION
    with pytest.raises(ToolError, match=NOT_RUN_MESSAGE):
        await wikipedia_not_run(WikipediaInput(query="Kyoto"), cast(ToolContext, None))


def test_rescoring_sends_a_tool_decision_that_names_a_document_to_the_llm_planner(
    dataset: EvalDataset, settings: Settings
) -> None:
    tool_record = decision_record("rag-02", "rag", "tool", 0.95)
    llm_run = {"rag-02": tool_record.model_copy(update={"planner": "llm", "predicted_route": "rag", "decision": None})}

    rescored = rescore([tool_record], dataset, evaluation_registry(settings), THRESHOLDS, llm_run)

    assert rescored[0].predicted_route == "rag"
    assert rescored[0].decision is not None
    assert rescored[0].decision.fallback_reason == "tool_matches_document"
