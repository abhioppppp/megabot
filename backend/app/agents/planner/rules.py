import re
from collections.abc import Iterable

from app.agents.planner.catalog import (
    SEARCHABLE_KINDS,
    CatalogTableEntry,
    PlannerCatalog,
)
from app.agents.planner.schema import (
    PART_ROUTES,
    DroppedPart,
    Plan,
    PlanDecision,
    PlanPart,
    PlanRoute,
)
from app.agents.tools.registry import ToolArgumentsError, ToolRegistry, UnknownToolError
from app.services.retrieval import STOPWORDS

WORD_PATTERN = re.compile(r"[a-z0-9_']+")
SMALL_TALK_PATTERN = re.compile(
    r"^(?:(?:hi|hello|hey|hiya|yo|howdy|greetings|good (?:morning|afternoon|evening|night)|"
    r"thanks|thank you|thankyou|thx|ty|cheers|ok|okay|cool|great|nice|awesome|bye|goodbye|see you|"
    r"how are you|how are you doing|what's up|whats up|sup|who are you|what can you do)"
    r"(?: (?:there|genworxbot|genworx bot|bot|so much|a lot|again|very much|everyone|all))*)"
    r"(?: (?:hi|hello|hey|thanks|thank you|genworxbot|genworx bot))*$"
)
AGGREGATE_WORDS = frozenset({"total", "average", "count", "sum", "per"})
AGGREGATE_PHRASES = ("how many",)
DOCUMENT_WORDS = frozenset(
    {
        "document", "documents", "doc", "docs", "pdf", "pdfs", "file", "files", "upload", "uploaded",
        "report", "reports", "notes", "slides", "deck", "spreadsheet", "attachment", "manual", "guide",
    }
)
DOCUMENT_PHRASES = ("according to",)
FILENAME_WORD_PATTERN = re.compile(r"[a-z0-9]+")
GENERIC_FILENAME_WORDS = frozenset(
    {
        "sample", "example", "file", "final", "copy", "draft", "new", "the", "and", "for",
        "book", "chapter", "part", "phase", "volume", "note", "report", "document", "data", "version",
    }
)
KNOWLEDGE_LOOKUP_TOOLS = frozenset({"wikipedia_lookup"})
MIN_FILENAME_WORD_LENGTH = 3
MIN_COLUMN_WORD_LENGTH = 4
LISTING_TOOL = "list_documents"
SCHEMA_WORDS = frozenset(
    {"column", "columns", "contain", "contains", "tables", "ready", "status", "processed", "processing", "failed"}
)
LISTING_WORDS = frozenset(
    {"file", "files", "document", "documents", "doc", "docs", "pdf", "pdfs", "upload", "uploads", "uploaded"}
)
RANKING_WORDS = frozenset(
    {
        "most", "fewest", "least", "highest", "lowest", "largest", "smallest", "biggest", "top", "bottom",
        "maximum", "minimum", "rank", "ranked", "ranking",
    }
)
MIN_MATCHING_COLUMNS = 2
GENERIC_COLUMN_WORDS = frozenset({"name", "date", "type", "number", "code", "value", "status", "file", "document"})


def normalize(text: str) -> str:
    lowered = re.sub(r"[^a-z0-9' ]+", " ", text.lower().replace("’", "'"))
    return " ".join(lowered.split())


def is_small_talk(question: str) -> bool:
    normalized = normalize(question)
    return bool(normalized) and SMALL_TALK_PATTERN.match(normalized) is not None


def chat_decision(reason: str) -> PlanDecision:
    return PlanDecision(plan=Plan(route="chat", intent="small talk", reason=reason), source="rules")


def pre_route(question: str, catalog: PlannerCatalog) -> PlanDecision | None:
    if is_small_talk(question):
        return chat_decision("Greeting or small talk, answered directly without the planner.")
    if catalog.is_empty:
        return chat_decision("You have no documents, tables or tools, so the question goes straight to chat.")
    return None


def mentions_aggregate(normalized: str, words: set[str]) -> bool:
    return bool(words & AGGREGATE_WORDS) or any(phrase in normalized for phrase in AGGREGATE_PHRASES)


def mentions_column(normalized: str, words: set[str], column_names: frozenset[str]) -> bool:
    for column in column_names:
        if column in words or (" " in column.replace("_", " ") and column.replace("_", " ") in normalized):
            return True
    return False


def filename_words(catalog: PlannerCatalog) -> set[str]:
    words: set[str] = set()
    for document in catalog.documents:
        words.update(name_words(document.name))
    return words


def mentions_documents(normalized: str, words: set[str], catalog: PlannerCatalog) -> bool:
    if words & DOCUMENT_WORDS or any(phrase in normalized for phrase in DOCUMENT_PHRASES):
        return True
    return bool({singular(word) for word in words} & filename_words(catalog))


def fallback_route(question: str, catalog: PlannerCatalog) -> Plan:
    normalized = normalize(question)
    words = set(WORD_PATTERN.findall(normalized))
    if catalog.has_tables and mentions_aggregate(normalized, words):
        return Plan(route="sql", intent="data question", reason="Fallback rules: the question asks for an aggregate.")
    if catalog.has_tables and mentions_column(normalized, words, catalog.column_names):
        return Plan(route="sql", intent="data question", reason="Fallback rules: the question names a known column.")
    if catalog.has_documents and mentions_documents(normalized, words, catalog):
        return Plan(
            route="rag", intent="document question", reason="Fallback rules: the question refers to your documents."
        )
    return Plan(
        route="chat",
        intent="general question",
        reason="Fallback rules: the question does not refer to your files, so it is answered directly.",
    )


def tool_problem(
    plan: Plan, catalog: PlannerCatalog, registry: ToolRegistry, tool_chosen_later: bool = False
) -> str | None:
    call = plan.tool_call
    if call is None and tool_chosen_later and catalog.has_tools:
        return None
    if call is None:
        return "the plan asked for a tool but gave no tool_call"
    if call.tool not in catalog.tool_names():
        return f"there is no tool named {call.tool}"
    try:
        registry.validate_call(call.tool, call.args)
    except (UnknownToolError, ToolArgumentsError) as error:
        return f"the arguments for {call.tool} are invalid: {error}"
    return None


def part_problem(
    part: PlanPart, plan: Plan, catalog: PlannerCatalog, registry: ToolRegistry, tool_chosen_later: bool = False
) -> str | None:
    if part == "documents" and not catalog.has_documents:
        return "you have no searchable documents"
    if part == "data" and not catalog.has_tables:
        return "you have no data tables"
    if part == "tool":
        return tool_problem(plan, catalog, registry, tool_chosen_later)
    return None


def collapsed_route(parts: list[PlanPart]) -> PlanRoute:
    if not parts:
        return "chat"
    if len(parts) == 1:
        return PART_ROUTES[parts[0]]
    return "hybrid"


def reports_its_own_failure(plan: Plan, catalog: PlannerCatalog) -> bool:
    return plan.route == "tool" and catalog.has_tools


def sanitize(
    plan: Plan, catalog: PlannerCatalog, registry: ToolRegistry, tool_chosen_later: bool = False
) -> tuple[Plan, list[DroppedPart]]:
    if reports_its_own_failure(plan, catalog):
        return plan.model_copy(update={"combine": [], "documents_first": False}), []
    kept: list[PlanPart] = []
    dropped: list[DroppedPart] = []
    for part in plan.parts():
        problem = part_problem(part, plan, catalog, registry, tool_chosen_later)
        if problem is None:
            kept.append(part)
        else:
            dropped.append(DroppedPart(part=part, reason=problem))
    route = collapsed_route(kept)
    cleaned = plan.model_copy(
        update={
            "route": route,
            "combine": kept if route == "hybrid" else [],
            "documents_first": plan.documents_first and "documents" in kept and "data" in kept,
            "tool_call": plan.tool_call if "tool" in kept else None,
        }
    )
    return cleaned, dropped


def singular(word: str) -> str:
    if len(word) > MIN_FILENAME_WORD_LENGTH and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def name_words(name: str) -> set[str]:
    stem = name.lower().rsplit(".", 1)[0]
    return {
        singular(word)
        for word in FILENAME_WORD_PATTERN.findall(stem)
        if len(word) >= MIN_FILENAME_WORD_LENGTH and not word.isdigit() and singular(word) not in GENERIC_FILENAME_WORDS
    }


def question_words(question: str) -> set[str]:
    return {singular(word) for word in WORD_PATTERN.findall(normalize(question))}


def matched_document(question: str, catalog: PlannerCatalog) -> tuple[str, str] | None:
    words = question_words(question)
    for document in catalog.documents:
        if document.kind not in SEARCHABLE_KINDS:
            continue
        shared = sorted(words & name_words(document.name))
        if shared:
            return document.name, shared[0]
    return None


def is_steerable(plan: Plan) -> bool:
    if plan.route == "chat":
        return True
    return plan.route == "tool" and plan.tool_call is not None and plan.tool_call.tool in KNOWLEDGE_LOOKUP_TOOLS


def steer_reason(plan: Plan, word: str, filename: str) -> str:
    chosen = plan.tool_call.tool if plan.route == "tool" and plan.tool_call is not None else plan.route
    return (
        f"The planner chose {chosen}, but your question mentions '{word}', which matches {filename}, "
        "so your documents are searched first."
    )


def steer_to_documents(plan: Plan, question: str, catalog: PlannerCatalog) -> Plan | None:
    if not plan.safe or not is_steerable(plan):
        return None
    match = matched_document(question, catalog)
    if match is None:
        return None
    filename, word = match
    return plan.model_copy(
        update={
            "route": "rag",
            "combine": [],
            "documents_first": False,
            "tool_call": None,
            "reason": steer_reason(plan, word, filename),
        }
    )


def words_in_columns(column_names: Iterable[str]) -> set[str]:
    return {
        singular(word)
        for column in column_names
        for word in FILENAME_WORD_PATTERN.findall(column.lower().replace("_", " "))
        if len(word) >= MIN_COLUMN_WORD_LENGTH and word not in GENERIC_COLUMN_WORDS and word not in STOPWORDS
    }


def column_words(catalog: PlannerCatalog) -> set[str]:
    return words_in_columns(catalog.column_names)


def table_name_words(catalog: PlannerCatalog) -> set[str]:
    return {word for document in catalog.documents if document.kind == "table" for word in name_words(document.name)}


def asks_for_table_data(question: str, catalog: PlannerCatalog) -> bool:
    normalized = normalize(question)
    words = set(WORD_PATTERN.findall(normalized))
    if not catalog.has_tables or words & SCHEMA_WORDS:
        return False
    if question_words(question) & column_words(catalog):
        return True
    if words & LISTING_WORDS:
        return False
    return mentions_aggregate(normalized, words) or bool(question_words(question) & table_name_words(catalog))


def steer_to_tables(plan: Plan, question: str, catalog: PlannerCatalog) -> Plan | None:
    if not plan.safe or plan.route != "tool" or plan.tool_call is None or plan.tool_call.tool != LISTING_TOOL:
        return None
    if not asks_for_table_data(question, catalog):
        return None
    return plan.model_copy(
        update={
            "route": "sql",
            "combine": [],
            "documents_first": False,
            "tool_call": None,
            "reason": "The planner wanted to list your files first, but the answer is in your tables, so they are "
            "queried directly.",
        }
    )


def asks_for_ranking_or_total(question: str) -> bool:
    normalized = normalize(question)
    words = set(WORD_PATTERN.findall(normalized))
    return bool(words & RANKING_WORDS) or mentions_aggregate(normalized, words)


def table_with_the_answer(question: str, catalog: PlannerCatalog) -> CatalogTableEntry | None:
    if not asks_for_ranking_or_total(question):
        return None
    asked = question_words(question)
    for table in catalog.tables:
        if len(asked & words_in_columns(column.name for column in table.columns)) >= MIN_MATCHING_COLUMNS:
            return table
    return None


def steer_to_text_and_table(plan: Plan, question: str, catalog: PlannerCatalog) -> Plan | None:
    if not plan.safe or plan.route != "rag":
        return None
    table = table_with_the_answer(plan.query_for(question), catalog)
    if table is None:
        return None
    return plan.model_copy(
        update={
            "route": "hybrid",
            "combine": ["documents", "data"],
            "documents_first": False,
            "reason": f"Your question asks for figures that are in a table from {table.label}, so that table is "
            "queried as well as your documents.",
        }
    )
