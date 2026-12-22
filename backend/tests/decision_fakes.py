from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import OPENROUTER_BASE_URL
from app.llm.decisions import DecisionQuestion, DecisionResponse, DecisionResult
from app.llm.errors import DecisionError

DECISIONS_URL = f"{OPENROUTER_BASE_URL}/decisions"
DECISION_MODEL = "test/decider:free"
ALL_AGENTS: tuple[str, ...] = ("chat", "rag", "sql", "tool", "hybrid")


def noul(value: float) -> dict[str, Any]:
    return {"type": "noul", "noul": value, "confidence": 0.9}


def choice(agent: str, probability: float, offered: Sequence[str]) -> dict[str, Any]:
    others = [option for option in offered if option != agent]
    rest = (1.0 - probability) / len(others) if others else 0.0
    probabilities = {option: (probability if option == agent else rest) for option in offered}
    probabilities.setdefault(agent, probability)
    return {"type": "choice", "choice": agent, "probabilities": probabilities, "confidence": probability}


def decision_body(
    agent: str = "rag",
    probability: float = 0.9,
    guard: float = 0.05,
    rewrite: float = 0.05,
    multi_hop: float | None = 0.1,
    documents_first: float | None = None,
    offered: Sequence[str] = ALL_AGENTS,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    answers: dict[str, Any] = {
        "guard": noul(guard),
        "agent": choice(agent, probability, offered),
        "needs_rewrite": noul(rewrite),
    }
    if multi_hop is not None:
        answers["multi_hop"] = noul(multi_hop)
    if documents_first is not None:
        answers["documents_first"] = noul(documents_first)
    answers.update(overrides or {})
    return {
        "id": "gen-dec-test",
        "model": DECISION_MODEL,
        "answers": answers,
        "usage": {"input_tokens": 120, "output_tokens": 0, "cost": 0},
    }


def decision_response(**values: Any) -> DecisionResponse:
    return DecisionResponse.model_validate(decision_body(**values))


def decision_reply(**values: Any) -> httpx.Response:
    return httpx.Response(200, json=decision_body(**values))


@dataclass
class ScriptedDecisions:
    replies: list[DecisionResponse | DecisionError] = field(default_factory=list)
    calls: list[tuple[dict[str, DecisionQuestion], str]] = field(default_factory=list)

    async def decide(self, questions: dict[str, DecisionQuestion], state: str) -> DecisionResult:
        self.calls.append((questions, state))
        reply = self.replies.pop(0)
        if isinstance(reply, DecisionError):
            raise reply
        return DecisionResult(response=reply, latency_ms=5, requests=1)

    def offered(self, call: int = 0) -> list[str]:
        criteria = self.calls[call][0]["agent"].criteria
        return list(criteria)


class UnexpectedDecisions:
    async def decide(self, questions: dict[str, DecisionQuestion], state: str) -> DecisionResult:
        raise AssertionError("This test must not call the decision model")
