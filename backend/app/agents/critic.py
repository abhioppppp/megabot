import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

from app.agents.rag import StructuredGateway, sources_block
from app.agents.trace import TraceEmitter, trace_step
from app.agents.untrusted import UNTRUSTED_RULE
from app.llm.errors import LLMError
from app.llm.types import ChatMessage, Tier
from app.services.citations import NumberedSource

CRITIC_TIER: Tier = "router"
MAX_UNSUPPORTED_CLAIMS = 8
MAX_CLAIM_CHARACTERS = 300
CITATION_PATTERN = re.compile(r"\[(\d+)\]")

CRITIC_PROMPT = (
    "You review an answer that was written from numbered sources. Decide whether every factual statement in "
    "the answer is supported by the sources shown. Set grounded to true only if nothing in the answer goes "
    "beyond what the sources say. List each unsupported statement briefly in unsupported_claims, or leave "
    "the list empty when the answer is grounded.\n" + UNTRUSTED_RULE
)

STRICTER_INSTRUCTION = (
    "\n\nA reviewer found that an earlier answer made statements the sources do not support:\n{claims}\n"
    "Write the answer again using only facts stated in the sources. Leave out anything the sources do not "
    "say, and cite every statement."
)


class CriticVerdict(BaseModel):
    grounded: bool
    unsupported_claims: list[str] = Field(default_factory=list)

    def claims(self) -> list[str]:
        return [claim[:MAX_CLAIM_CHARACTERS] for claim in self.unsupported_claims[:MAX_UNSUPPORTED_CLAIMS]]


def cited_numbers(answer: str) -> set[int]:
    return {int(number) for number in CITATION_PATTERN.findall(answer)}


def cited_sources(answer: str, sources: Sequence[NumberedSource]) -> list[NumberedSource]:
    numbers = cited_numbers(answer)
    chosen = [source for source in sources if source.n in numbers]
    return chosen or list(sources)


def critic_messages(question: str, answer: str, sources: Sequence[NumberedSource]) -> list[ChatMessage]:
    material = f"Question: {question}\n\nSources:\n\n{sources_block(sources)}\n\nAnswer to review:\n{answer}"
    return [{"role": "system", "content": CRITIC_PROMPT}, {"role": "user", "content": material}]


def stricter_instruction(verdict: CriticVerdict) -> str:
    claims = "\n".join(f"- {claim}" for claim in verdict.claims()) or "- (no specific statements were listed)"
    return STRICTER_INSTRUCTION.format(claims=claims)


async def critique(
    run: TraceEmitter,
    structured: StructuredGateway,
    question: str,
    answer: str,
    sources: Sequence[NumberedSource],
    attempt: int,
) -> CriticVerdict | None:
    checked = cited_sources(answer, sources)
    data = {"kind": "llm", "attempt": attempt, "sources": [source.n for source in checked]}
    async with trace_step(run, "critic_verdict", data) as step:
        try:
            result = await structured.generate_structured(
                CriticVerdict, critic_messages(question, answer, checked), CRITIC_TIER
            )
        except LLMError as error:
            step.record(skipped=f"the critic could not run: {error}", chat_requests=None)
            return None
        verdict = result.value
        step.record(
            grounded=verdict.grounded, unsupported_claims=verdict.claims(), chat_requests=len(result.calls)
        )
        return verdict
