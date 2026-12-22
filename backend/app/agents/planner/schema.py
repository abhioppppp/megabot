from typing import Any, Literal

from pydantic import BaseModel, Field

PlanRoute = Literal["chat", "rag", "sql", "hybrid", "tool"]
PlanPart = Literal["documents", "data", "tool"]
PlanSource = Literal["manual", "rules", "planner", "fallback", "decision"]
DecisionFallbackReason = Literal[
    "rewrite_needed",
    "low_confidence",
    "uncertain_guard",
    "unavailable_agent",
    "refused",
    "invalid_response",
    "timeout",
    "error",
    "message_too_long",
    "tool_matches_document",
]

PART_ROUTES: dict[PlanPart, PlanRoute] = {"documents": "rag", "data": "sql", "tool": "tool"}
ROUTE_PARTS: dict[PlanRoute, list[PlanPart]] = {
    "chat": [],
    "rag": ["documents"],
    "sql": ["data"],
    "tool": ["tool"],
    "hybrid": [],
}
PART_ORDER: tuple[PlanPart, ...] = ("documents", "data", "tool")


class ToolCallRequest(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class Plan(BaseModel):
    route: PlanRoute
    combine: list[PlanPart] = Field(default_factory=list)
    documents_first: bool = False
    tool_call: ToolCallRequest | None = None
    rewritten_query: str = ""
    intent: str = ""
    reason: str = ""
    safe: bool = True

    def parts(self) -> list[PlanPart]:
        requested = self.combine if self.route == "hybrid" else ROUTE_PARTS[self.route]
        return [part for part in PART_ORDER if part in requested]

    def query_for(self, question: str) -> str:
        return self.rewritten_query.strip() or question


class DroppedPart(BaseModel):
    part: PlanPart
    reason: str


class DecisionSummary(BaseModel):
    model: str | None = None
    offered: list[PlanRoute] = Field(default_factory=list)
    agent: PlanRoute | None = None
    agent_probability: float | None = None
    probabilities: dict[str, float] = Field(default_factory=dict)
    guard: float | None = None
    needs_rewrite: float | None = None
    multi_hop: float | None = None
    documents_first: float | None = None
    refused_questions: list[str] = Field(default_factory=list)
    fallback_used: bool = False
    fallback_reason: DecisionFallbackReason | None = None
    fallback_detail: str | None = None
    latency_ms: int | None = None
    requests: int = 0


class PlanDecision(BaseModel):
    plan: Plan
    source: PlanSource
    dropped: list[DroppedPart] = Field(default_factory=list)
    fallback_used: bool = False
    planner_error: str | None = None
    chat_requests: int | None = 0
    decision: DecisionSummary | None = None


class DecisionAttempt(BaseModel):
    summary: DecisionSummary
    plan: Plan | None = None
