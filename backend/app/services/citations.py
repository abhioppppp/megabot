import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.schemas.threads import Citation

MARKER_PATTERN = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
FENCED_CODE_PATTERN = re.compile(r"```.*?(```|$)", re.DOTALL)
INLINE_CODE_PATTERN = re.compile(r"`[^`\n]*`")
SNIPPET_CHARACTERS = 240


@dataclass(frozen=True)
class NumberedSource:
    n: int
    chunk_id: int
    document_id: str
    filename: str
    page: int | None
    heading_path: list[str]
    content: str
    snippet: str
    score: float
    origin: str = "normal"
    entity_path: tuple[str, ...] = ()


def without_code(text: str) -> str:
    return INLINE_CODE_PATTERN.sub(" ", FENCED_CODE_PATTERN.sub(" ", text))


def extract_markers(text: str) -> list[int]:
    numbers: list[int] = []
    for match in MARKER_PATTERN.finditer(without_code(text)):
        for part in match.group(1).split(","):
            number = int(part.strip())
            if number not in numbers:
                numbers.append(number)
    return numbers


def make_snippet(text: str) -> str:
    flattened = " ".join(text.split())
    if len(flattened) <= SNIPPET_CHARACTERS:
        return flattened
    return flattened[:SNIPPET_CHARACTERS].rsplit(" ", 1)[0] + "…"


def map_citations(answer: str, sources: Sequence[NumberedSource]) -> list[Citation]:
    by_number = {source.n: source for source in sources}
    return [
        Citation(
            n=number,
            document_id=by_number[number].document_id,
            filename=by_number[number].filename,
            page=by_number[number].page,
            snippet=by_number[number].snippet,
            chunk_id=by_number[number].chunk_id,
            score=round(by_number[number].score, 5),
        )
        for number in extract_markers(answer)
        if number in by_number
    ]
