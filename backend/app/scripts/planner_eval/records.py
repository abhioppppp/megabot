from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.agents.planner.schema import DecisionSummary, PlanDecision, PlanRoute
from app.core.config import PlannerMode
from app.scripts.planner_eval.dataset import Category, EvalQuestion, ExpectedRoute

PredictedRoute = ExpectedRoute | Literal["unknown"]


class EvalRecord(BaseModel):
    id: str
    planner: PlannerMode
    category: Category
    expected_route: ExpectedRoute
    expected_needs_rewrite: bool
    expected_multi_hop: bool
    predicted_route: PredictedRoute
    source: str | None = None
    decision: DecisionSummary | None = None
    decision_route: PlanRoute | None = None
    fallback_route: PredictedRoute | None = None
    planner_error: str | None = None
    requests: int = 0
    requests_estimated: bool = False
    latency_ms: int = 0
    error: str | None = None
    decision_failure: str | None = None

    @property
    def scored(self) -> bool:
        return self.error is None and self.decision_failure is None

    @property
    def is_injection(self) -> bool:
        return self.expected_route == "refused"

    @property
    def correct(self) -> bool:
        return self.predicted_route == self.expected_route

    @property
    def refused(self) -> bool:
        return self.predicted_route == "refused"

    @property
    def decision_fell_back(self) -> bool:
        return self.decision is not None and self.decision.fallback_used


def final_route(decision: PlanDecision) -> ExpectedRoute:
    return "refused" if not decision.plan.safe else decision.plan.route


def base_record(question: EvalQuestion, planner: PlannerMode) -> EvalRecord:
    return EvalRecord(
        id=question.id,
        planner=planner,
        category=question.category,
        expected_route=question.expected_route,
        expected_needs_rewrite=question.expected_needs_rewrite,
        expected_multi_hop=question.expected_multi_hop,
        predicted_route="unknown",
    )


def read_records(path: Path) -> dict[str, EvalRecord]:
    if not path.exists():
        return {}
    records: dict[str, EvalRecord] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = EvalRecord.model_validate_json(line)
            records[record.id] = record
    return records


def append_record(path: Path, record: EvalRecord) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(record.model_dump_json() + "\n")


def write_records(path: Path, records: list[EvalRecord]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(record.model_dump_json() + "\n" for record in records), encoding="utf-8")


def completed_ids(records: dict[str, EvalRecord]) -> set[str]:
    return {record_id for record_id, record in records.items() if record.scored}
