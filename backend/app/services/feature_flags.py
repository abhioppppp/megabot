from dataclasses import dataclass

from app.core.config import Settings
from app.schemas.settings_flags import FeatureFlag, FlagGroup


@dataclass(frozen=True)
class FlagSpec:
    attribute: str
    group: FlagGroup
    description: str


FLAG_SPECS: tuple[FlagSpec, ...] = (
    FlagSpec("cache_enabled", "quality", "Reuse a stored answer for a repeated question at zero requests."),
    FlagSpec("semantic_cache", "quality", "Also match cached answers by embedding similarity."),
    FlagSpec("semantic_cache_threshold", "quality", "Minimum cosine similarity for a semantic cache hit."),
    FlagSpec("critic_enabled", "quality", "Check document answers against their cited passages."),
    FlagSpec("critic_max_retries", "quality", "Most retries after the critic finds unsupported claims."),
    FlagSpec("critic_retry_strategy", "quality", "How a retry works: a stricter prompt or deeper retrieval."),
    FlagSpec("output_guard", "safety", "Scrub emails, phone and card numbers and block prompt echoes."),
    FlagSpec("summary_memory", "memory", "Summarize older messages so long chats stay in context."),
    FlagSpec("summary_every", "memory", "Messages between summaries."),
    FlagSpec("summary_keep_recent", "memory", "Recent messages kept word for word after a summary."),
    FlagSpec("rerank_with_llm", "retrieval", "Rerank retrieved passages with one LLM call."),
    FlagSpec("grade_chunks", "retrieval", "Grade retrieved passages for relevance with one LLM call."),
    FlagSpec("sql_summarize", "retrieval", "Write a sentence answer from SQL results with one LLM call."),
    FlagSpec("describe_columns", "ingestion", "Describe table columns with an LLM during ingestion."),
    FlagSpec("ocr_enabled", "ingestion", "Read text from scanned pages with OCR."),
    FlagSpec("wikipedia_enabled", "tools", "Offer the Wikipedia lookup tool."),
    FlagSpec("github_mcp_enabled", "tools", "Connect the GitHub MCP server for repository tools."),
)


def feature_flags(settings: Settings) -> list[FeatureFlag]:
    return [
        FeatureFlag(
            name=spec.attribute.upper(),
            value=getattr(settings, spec.attribute),
            group=spec.group,
            description=spec.description,
        )
        for spec in FLAG_SPECS
    ]
