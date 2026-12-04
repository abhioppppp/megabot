import hashlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, Field

from app.ingestion.parsed import (
    ParsedDocument,
    TableRef,
    TextBlock,
    load_parsed_document,
)

HEADING_SEPARATOR = " > "
TABLE_CELL_SEPARATOR = "; "


class ChildChunk(BaseModel):
    content: str
    embed_text: str
    content_hash: str


class ParentChunk(BaseModel):
    content: str
    content_hash: str
    page: int | None
    pages: list[int] = Field(default_factory=list)
    heading_path: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    children: list[ChildChunk] = Field(default_factory=list)


@dataclass(frozen=True)
class ChunkRequest:
    document_dir: str
    include_text: bool
    tables_as_text: tuple[str, ...]
    parent_chars: int
    child_chars: int
    child_overlap: int


@dataclass(frozen=True)
class TextUnit:
    text: str
    page: int | None
    heading_path: tuple[str, ...]
    source: str


@dataclass
class ParentDraft:
    heading_path: tuple[str, ...]
    units: list[TextUnit] = field(default_factory=list)

    @property
    def length(self) -> int:
        return sum(len(unit.text) for unit in self.units) + 2 * max(len(self.units) - 1, 0)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def find_break(text: str, start: int, end: int) -> int:
    if end >= len(text):
        return len(text)
    floor = start + (end - start) // 2
    for separator in ("\n\n", "\n", ". ", " "):
        position = text.rfind(separator, floor, end)
        if position != -1:
            return position + len(separator)
    return end


def next_start(text: str, end: int, overlap: int, previous_start: int) -> int:
    start = max(end - overlap, previous_start + 1)
    if start <= 0 or start >= len(text) or text[start - 1].isspace():
        return start
    space = text.find(" ", start, end)
    return space + 1 if space != -1 else start


def split_text(text: str, size: int, overlap: int = 0) -> list[str]:
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = find_break(text, start, min(start + size, len(text)))
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        start = next_start(text, end, overlap, start)
    return pieces


def heading_stack(stack: list[tuple[int, str]], block: TextBlock) -> list[tuple[int, str]]:
    level = block.level or 1
    return [*[entry for entry in stack if entry[0] < level], (level, block.text)]


def text_units(parsed: ParsedDocument, parent_chars: int) -> Iterator[TextUnit]:
    stack: list[tuple[int, str]] = []
    for block in parsed.blocks:
        if block.kind == "heading":
            stack = heading_stack(stack, block)
            continue
        path = tuple(text for _level, text in stack) or ((block.heading,) if block.heading else ())
        for piece in split_text(block.text, parent_chars):
            yield TextUnit(text=piece, page=block.page, heading_path=path, source=block.source)


def table_cell(value: object) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).split())


def table_row_line(columns: list[str], row: tuple[object, ...]) -> str:
    cells = [f"{column}: {table_cell(value)}" for column, value in zip(columns, row, strict=True) if table_cell(value)]
    return TABLE_CELL_SEPARATOR.join(cells)


def table_label(table: TableRef) -> str:
    if table.sheet:
        return f"Sheet {table.sheet}"
    if table.page is not None:
        return f"Table on page {table.page}"
    return f"Table {table.name}"


def table_units(document_dir: Path, table: TableRef, parent_chars: int) -> Iterator[TextUnit]:
    frame = pd.read_parquet(document_dir / table.path)
    columns = [str(column) for column in frame.columns]
    rows = (table_row_line(columns, row) for row in frame.itertuples(index=False))
    text = "\n".join(line for line in rows if line)
    for piece in split_text(text, parent_chars):
        yield TextUnit(text=piece, page=table.page, heading_path=(table_label(table),), source="table")


def group_into_parents(units: Iterator[TextUnit], parent_chars: int) -> list[ParentDraft]:
    drafts: list[ParentDraft] = []
    for unit in units:
        current = drafts[-1] if drafts else None
        fits = current is not None and current.length + 2 + len(unit.text) <= parent_chars
        if current is not None and current.heading_path == unit.heading_path and fits:
            current.units.append(unit)
        else:
            drafts.append(ParentDraft(heading_path=unit.heading_path, units=[unit]))
    return drafts


def embedding_text(heading_path: tuple[str, ...], content: str) -> str:
    if not heading_path:
        return content
    return f"{HEADING_SEPARATOR.join(heading_path)}\n\n{content}"


def build_parent(draft: ParentDraft, child_chars: int, child_overlap: int) -> ParentChunk:
    content = "\n\n".join(unit.text for unit in draft.units)
    pages = sorted({unit.page for unit in draft.units if unit.page is not None})
    children = [
        ChildChunk(
            content=piece,
            embed_text=embedding_text(draft.heading_path, piece),
            content_hash=sha256_text(piece),
        )
        for piece in split_text(content, child_chars, child_overlap)
    ]
    return ParentChunk(
        content=content,
        content_hash=sha256_text(content),
        page=pages[0] if pages else None,
        pages=pages,
        heading_path=list(draft.heading_path),
        sources=sorted({unit.source for unit in draft.units}),
        children=children,
    )


def chunk_units(request: ChunkRequest, parsed: ParsedDocument) -> Iterator[TextUnit]:
    document_dir = Path(request.document_dir)
    if request.include_text:
        yield from text_units(parsed, request.parent_chars)
    wanted = set(request.tables_as_text)
    for table in parsed.tables:
        if table.name in wanted:
            yield from table_units(document_dir, table, request.parent_chars)


def build_chunks(request: ChunkRequest) -> list[dict[str, object]]:
    parsed = load_parsed_document(Path(request.document_dir))
    drafts = group_into_parents(chunk_units(request, parsed), request.parent_chars)
    parents = [build_parent(draft, request.child_chars, request.child_overlap) for draft in drafts]
    return [parent.model_dump() for parent in parents if parent.children]
