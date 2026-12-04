from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.ingestion.ocr import OcrOptions

PARSED_DOCUMENT_FILENAME = "parsed.json"

BlockKind = Literal["heading", "text"]
BlockSource = Literal["text", "ocr"]


class ParseError(Exception):
    pass


class TextBlock(BaseModel):
    kind: BlockKind
    text: str
    page: int | None = None
    heading: str | None = None
    level: int | None = None
    source: BlockSource = "text"


class TableRef(BaseModel):
    name: str
    path: str
    rows: int
    columns: list[str]
    page: int | None = None
    sheet: str | None = None


class ParsedDocument(BaseModel):
    source_extension: str
    parser: str
    page_count: int | None = None
    blocks: list[TextBlock] = Field(default_factory=list)
    tables: list[TableRef] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ParseSummary(BaseModel):
    parsed_path: str
    parser: str
    page_count: int | None
    block_count: int
    table_count: int
    character_count: int
    warnings: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class ParseRequest:
    source_path: str
    output_dir: str
    extension: str
    parser_backend: str
    ocr: OcrOptions


def summarize(parsed: ParsedDocument, parsed_path: Path) -> ParseSummary:
    return ParseSummary(
        parsed_path=str(parsed_path),
        parser=parsed.parser,
        page_count=parsed.page_count,
        block_count=len(parsed.blocks),
        table_count=len(parsed.tables),
        character_count=sum(len(block.text) for block in parsed.blocks),
        warnings=parsed.warnings,
    )


def load_parsed_document(document_dir: Path) -> ParsedDocument:
    return ParsedDocument.model_validate_json(
        (document_dir / PARSED_DOCUMENT_FILENAME).read_text(encoding="utf-8")
    )
