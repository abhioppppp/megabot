import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, Field

from app.ingestion.parsed import TableRef, load_parsed_document

GENERATED_COLUMN_PATTERN = re.compile(r"^column_\d+(_\d+)?$")
TABULAR_EXTENSIONS: frozenset[str] = frozenset({"csv", "xlsx", "json"})
MIN_CLEAN_ROWS = 2
MIN_CLEAN_COLUMNS = 2
MAX_CLEAN_EMPTY_RATIO = 0.3
MAX_CLEAN_GENERATED_HEADER_RATIO = 0.5
PREVIEW_ROWS = 3
PREVIEW_CELL_CHARACTERS = 40
PROSE_SAMPLE_CHARACTERS = 600


class TableProfile(BaseModel):
    name: str
    path: str
    rows: int
    column_names: list[str]
    sheet: str | None = None
    page: int | None = None
    empty_ratio: float
    generated_header_ratio: float
    numeric_column_ratio: float
    clean: bool
    problems: list[str] = Field(default_factory=list)
    preview: list[list[str]] = Field(default_factory=list)


class DocumentProfile(BaseModel):
    extension: str
    page_count: int | None
    block_count: int
    heading_count: int
    prose_characters: int
    ocr_characters: int
    tables: list[TableProfile] = Field(default_factory=list)
    prose_sample: str = ""

    @property
    def is_tabular_file(self) -> bool:
        return self.extension in TABULAR_EXTENSIONS

    @property
    def clean_tables(self) -> list[TableProfile]:
        return [table for table in self.tables if table.clean]

    @property
    def messy_tables(self) -> list[TableProfile]:
        return [table for table in self.tables if not table.clean]

    @property
    def text_characters(self) -> int:
        return self.prose_characters + self.ocr_characters


@dataclass(frozen=True)
class ProfileRequest:
    document_dir: str
    extension: str


def empty_cell_ratio(frame: pd.DataFrame) -> float:
    if frame.size == 0:
        return 1.0
    blank = frame.isna() | frame.astype(str).apply(lambda column: column.str.strip() == "")
    return float(blank.to_numpy().sum()) / frame.size


def generated_header_ratio(columns: list[str]) -> float:
    if not columns:
        return 1.0
    return sum(1 for column in columns if GENERATED_COLUMN_PATTERN.match(column)) / len(columns)


def numeric_column_ratio(frame: pd.DataFrame) -> float:
    if frame.shape[1] == 0:
        return 0.0
    numeric = 0
    for column in frame.columns:
        converted = pd.to_numeric(frame[column], errors="coerce")
        present = frame[column].notna().sum()
        if present and converted.notna().sum() >= present * 0.8:
            numeric += 1
    return numeric / frame.shape[1]


def table_problems(
    rows: int, columns: int, empty_ratio: float, header_ratio: float, from_tabular_file: bool
) -> list[str]:
    problems: list[str] = []
    if rows < MIN_CLEAN_ROWS:
        problems.append(f"only {rows} data row(s)")
    if columns < MIN_CLEAN_COLUMNS and not from_tabular_file:
        problems.append("a single column")
    if empty_ratio > MAX_CLEAN_EMPTY_RATIO:
        problems.append(f"{empty_ratio:.0%} empty cells")
    if header_ratio > MAX_CLEAN_GENERATED_HEADER_RATIO:
        problems.append("no usable header row")
    return problems


def preview_cell(value: object) -> str:
    text = "" if pd.isna(value) else str(value)
    return text[:PREVIEW_CELL_CHARACTERS]


def profile_table(document_dir: Path, table: TableRef, from_tabular_file: bool) -> TableProfile:
    frame = pd.read_parquet(document_dir / table.path)
    columns = [str(column) for column in frame.columns]
    empty_ratio = empty_cell_ratio(frame)
    header_ratio = generated_header_ratio(columns)
    problems = table_problems(len(frame), len(columns), empty_ratio, header_ratio, from_tabular_file)
    return TableProfile(
        name=table.name,
        path=table.path,
        rows=len(frame),
        column_names=columns,
        sheet=table.sheet,
        page=table.page,
        empty_ratio=round(empty_ratio, 3),
        generated_header_ratio=round(header_ratio, 3),
        numeric_column_ratio=round(numeric_column_ratio(frame), 3),
        clean=not problems,
        problems=problems,
        preview=[[preview_cell(value) for value in row] for row in frame.head(PREVIEW_ROWS).itertuples(index=False)],
    )


def profile_document(request: ProfileRequest) -> dict[str, object]:
    document_dir = Path(request.document_dir)
    parsed = load_parsed_document(document_dir)
    text_blocks = [block for block in parsed.blocks if block.kind == "text"]
    prose = [block.text for block in text_blocks if block.source == "text"]
    profile = DocumentProfile(
        extension=request.extension,
        page_count=parsed.page_count,
        block_count=len(parsed.blocks),
        heading_count=sum(1 for block in parsed.blocks if block.kind == "heading"),
        prose_characters=sum(len(text) for text in prose),
        ocr_characters=sum(len(block.text) for block in text_blocks if block.source == "ocr"),
        tables=[
            profile_table(document_dir, table, request.extension in TABULAR_EXTENSIONS) for table in parsed.tables
        ],
        prose_sample="\n".join(prose)[:PROSE_SAMPLE_CHARACTERS],
    )
    return profile.model_dump()
