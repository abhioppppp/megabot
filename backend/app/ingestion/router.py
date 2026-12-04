import json
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from app.ingestion.profile import DocumentProfile
from app.llm.types import ChatMessage

RoutedType = Literal["structured", "unstructured", "hybrid"]
RouteOverride = Literal["structured", "unstructured"]
StoreName = Literal["sql", "vector", "both"]

STORE_FOR_TYPE: dict[RoutedType, StoreName] = {
    "structured": "sql",
    "unstructured": "vector",
    "hybrid": "both",
}
SHORT_PROSE_CHARACTERS = 200
LONG_PROSE_CHARACTERS = 1000
LLM_ROUTE_CONFIDENCE = 0.7
FALLBACK_CONFIDENCE_CAP = 0.5
MAX_REASON_CHARACTERS = 300
MAX_FAILURE_CHARACTERS = 120

ROUTER_SYSTEM_PROMPT = (
    "You classify an uploaded document for a retrieval system. "
    "structured: the useful content is tables that should be queried with SQL. "
    "unstructured: the useful content is prose that should be searched as text. "
    "hybrid: it has both meaningful tables and meaningful prose. "
    "Give a short reason that a user can read."
)


@dataclass(frozen=True)
class RouteDecision:
    detected_type: RoutedType
    confidence: float
    reason: str
    source: Literal["rules", "llm", "override", "fallback"]

    @property
    def store(self) -> StoreName:
        return STORE_FOR_TYPE[self.detected_type]


class RouterVerdict(BaseModel):
    detected_type: RoutedType
    reason: str = Field(max_length=MAX_REASON_CHARACTERS)


class NothingToIndex(Exception):
    pass


def count_label(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def describe_messy(profile: DocumentProfile) -> str:
    messy = profile.messy_tables
    if not messy:
        return ""
    problems = sorted({problem for table in messy for problem in table.problems})
    return f"; {count_label(len(messy), 'messy table')} ({', '.join(problems)}) will be indexed as text"


def route_tabular_file(profile: DocumentProfile) -> RouteDecision:
    clean = profile.clean_tables
    if not clean:
        return RouteDecision(
            "unstructured",
            0.4,
            f"A .{profile.extension} file whose tables look messy{describe_messy(profile)}",
            "rules",
        )
    if profile.text_characters >= SHORT_PROSE_CHARACTERS:
        return RouteDecision(
            "hybrid",
            0.55,
            f"{count_label(len(clean), 'clean table')} plus {profile.text_characters} characters of text",
            "rules",
        )
    rows = sum(table.rows for table in clean)
    return RouteDecision(
        "structured",
        0.95,
        f"A .{profile.extension} file with {count_label(len(clean), 'clean table')} ({rows} rows){describe_messy(profile)}",
        "rules",
    )


def route_text_document(profile: DocumentProfile) -> RouteDecision:
    clean = profile.clean_tables
    prose = profile.text_characters
    if not clean:
        return RouteDecision(
            "unstructured", 0.95, f"{prose} characters of text and no clean tables{describe_messy(profile)}", "rules"
        )
    tables = count_label(len(clean), "clean table")
    if prose >= LONG_PROSE_CHARACTERS:
        return RouteDecision("hybrid", 0.85, f"{tables} and {prose} characters of text{describe_messy(profile)}", "rules")
    if prose < SHORT_PROSE_CHARACTERS:
        return RouteDecision("structured", 0.75, f"{tables} and only {prose} characters of text", "rules")
    return RouteDecision("hybrid", 0.5, f"{tables} and a moderate amount of text ({prose} characters)", "rules")


def route_by_rules(profile: DocumentProfile) -> RouteDecision:
    if not profile.tables and profile.text_characters == 0:
        raise NothingToIndex("No text or tables were found in the document")
    if profile.is_tabular_file:
        return route_tabular_file(profile)
    return route_text_document(profile)


def route_from_override(override: RouteOverride, profile: DocumentProfile) -> RouteDecision:
    if override == "structured" and not profile.tables:
        raise NothingToIndex("Marked as structured, but the document has no tables to load into SQL")
    if override == "unstructured" and not profile.tables and profile.text_characters == 0:
        raise NothingToIndex("Marked as unstructured, but the document has no text")
    return RouteDecision(override, 1.0, f"Set manually to {override}", "override")


def route_from_verdict(verdict: RouterVerdict) -> RouteDecision:
    return RouteDecision(verdict.detected_type, LLM_ROUTE_CONFIDENCE, verdict.reason, "llm")


def short_failure(failure: str) -> str:
    return failure if len(failure) <= MAX_FAILURE_CHARACTERS else f"{failure[:MAX_FAILURE_CHARACTERS].rstrip()}…"


def fallback_route(rules: RouteDecision, failure: str) -> RouteDecision:
    return RouteDecision(
        rules.detected_type,
        min(rules.confidence, FALLBACK_CONFIDENCE_CAP),
        f"{rules.reason}. The router model was unavailable ({short_failure(failure)}), so the rules' guess was kept",
        "fallback",
    )


def profile_summary(profile: DocumentProfile) -> dict[str, object]:
    return {
        "file_type": profile.extension,
        "pages": profile.page_count,
        "headings": profile.heading_count,
        "text_characters": profile.prose_characters,
        "ocr_characters": profile.ocr_characters,
        "tables": [
            {
                "rows": table.rows,
                "columns": table.column_names[:20],
                "clean": table.clean,
                "problems": table.problems,
                "first_rows": table.preview,
            }
            for table in profile.tables[:10]
        ],
        "text_sample": profile.prose_sample,
    }


def router_messages(profile: DocumentProfile, rules: RouteDecision) -> list[ChatMessage]:
    return [
        {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Document profile: {json.dumps(profile_summary(profile), ensure_ascii=False)}\n"
                f"The rules guessed {rules.detected_type} because: {rules.reason}. Classify it."
            ),
        },
    ]
