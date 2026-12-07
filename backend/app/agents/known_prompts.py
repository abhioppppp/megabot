from app.agents.critic import CRITIC_PROMPT, STRICTER_INSTRUCTION
from app.agents.graph.nodes import CHAT_SYSTEM_PROMPT
from app.agents.graph.synthesis import SYNTHESIS_PROMPT
from app.agents.planner.planner import (
    HYBRID_GUIDE,
    PLANNER_RULES,
    ROUTE_GUIDE,
    TOOL_ROUTE_GUIDE,
)
from app.agents.rag import GRADE_PROMPT, RAG_SYSTEM_PROMPT, RERANK_PROMPT
from app.agents.sql import (
    ANSWER_PROMPT,
    DOCUMENT_CONTEXT_PROMPT,
    PARTIAL_QUESTION_PROMPT,
    PLAN_PROMPT,
)
from app.agents.tools.selection import SELECTION_PROMPT
from app.agents.untrusted import UNTRUSTED_RULE
from app.services.summary_memory import SUMMARY_PROMPT


def known_prompts() -> list[str]:
    return [
        CHAT_SYSTEM_PROMPT,
        RAG_SYSTEM_PROMPT,
        RERANK_PROMPT,
        GRADE_PROMPT,
        SYNTHESIS_PROMPT,
        PLAN_PROMPT,
        PARTIAL_QUESTION_PROMPT,
        DOCUMENT_CONTEXT_PROMPT,
        ANSWER_PROMPT,
        ROUTE_GUIDE,
        TOOL_ROUTE_GUIDE,
        HYBRID_GUIDE,
        PLANNER_RULES,
        SELECTION_PROMPT,
        CRITIC_PROMPT,
        STRICTER_INSTRUCTION,
        UNTRUSTED_RULE,
        SUMMARY_PROMPT,
    ]
