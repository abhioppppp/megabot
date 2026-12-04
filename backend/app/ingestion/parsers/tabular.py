import csv
import io
import json
from pathlib import Path
from typing import Any

import pandas as pd

from app.ingestion.parsed import ParsedDocument, ParseError, TableRef, TextBlock
from app.ingestion.parsers.text import read_text
from app.ingestion.tables import save_table

CSV_SNIFF_CHARACTERS = 64 * 1024
CSV_DELIMITERS = ",;\t|"


def sheet_ref_name(index: int) -> str:
    return f"sheet_{index}"


def detect_delimiter(text: str) -> str:
    try:
        return csv.Sniffer().sniff(text[:CSV_SNIFF_CHARACTERS], delimiters=CSV_DELIMITERS).delimiter
    except csv.Error:
        return ","


def parse_csv(path: Path, output_dir: Path) -> ParsedDocument:
    text, encoding = read_text(path)
    try:
        frame = pd.read_csv(io.StringIO(text), sep=detect_delimiter(text))
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        raise ParseError(f"The CSV file could not be read: {error}") from error
    table = save_table(frame, output_dir, sheet_ref_name(1), sheet=path.stem)
    warnings = [] if encoding == "utf-8-sig" else [f"Decoded as {encoding}"]
    return ParsedDocument(
        source_extension="csv",
        parser="pandas",
        tables=[table] if table else [],
        warnings=warnings if table else [*warnings, "The CSV file has no data rows"],
    )


def parse_xlsx(path: Path, output_dir: Path) -> ParsedDocument:
    try:
        sheets = pd.read_excel(path, sheet_name=None, engine="openpyxl")
    except Exception as error:
        raise ParseError(f"The spreadsheet could not be read: {error}") from error
    tables: list[TableRef] = []
    warnings: list[str] = []
    for sheet_name, frame in sheets.items():
        table = save_table(frame, output_dir, sheet_ref_name(len(tables) + 1), sheet=str(sheet_name))
        if table is None:
            warnings.append(f"Sheet '{sheet_name}' is empty and was skipped")
        else:
            tables.append(table)
    return ParsedDocument(source_extension="xlsx", parser="pandas", tables=tables, warnings=warnings)


def is_record_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(item, dict) for item in value)


def is_scalar_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and not any(isinstance(item, (dict, list)) for item in value)


def json_frames(data: Any) -> dict[str, pd.DataFrame]:
    if is_record_list(data):
        return {"records": pd.json_normalize(data)}
    if is_scalar_list(data):
        return {"values": pd.DataFrame({"value": data})}
    if isinstance(data, dict) and data and all(is_record_list(value) for value in data.values()):
        return {str(key): pd.json_normalize(value) for key, value in data.items()}
    return {}


def parse_json(path: Path, output_dir: Path) -> ParsedDocument:
    text, _encoding = read_text(path)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ParseError(f"The JSON file is not valid JSON: {error.msg} at line {error.lineno}") from error
    frames = json_frames(data)
    if not frames:
        pretty = json.dumps(data, indent=2, ensure_ascii=False)
        return ParsedDocument(
            source_extension="json",
            parser="json",
            blocks=[TextBlock(kind="text", text=pretty)],
            warnings=["The JSON is not a list of records, so it was kept as text"],
        )
    tables: list[TableRef] = []
    for sheet_name, frame in frames.items():
        table = save_table(frame, output_dir, sheet_ref_name(len(tables) + 1), sheet=sheet_name)
        if table is not None:
            tables.append(table)
    return ParsedDocument(source_extension="json", parser="pandas", tables=tables)
