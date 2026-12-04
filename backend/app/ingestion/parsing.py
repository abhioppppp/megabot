from pathlib import Path

from app.ingestion.parsed import (
    PARSED_DOCUMENT_FILENAME,
    ParseError,
    ParsedDocument,
    ParseRequest,
    summarize,
)
from app.ingestion.parsers.office import parse_docx, parse_pptx
from app.ingestion.parsers.pdf import parse_pdf_with_docling, parse_pdf_with_pymupdf
from app.ingestion.parsers.tabular import parse_csv, parse_json, parse_xlsx
from app.ingestion.parsers.text import parse_text_file

GENERATED_FILE_PATTERNS: tuple[str, ...] = ("table_*.parquet", "sheet_*.parquet", PARSED_DOCUMENT_FILENAME)


def remove_previous_output(output_dir: Path) -> None:
    for pattern in GENERATED_FILE_PATTERNS:
        for path in output_dir.glob(pattern):
            path.unlink()


def parse_pdf(request: ParseRequest, source: Path, output_dir: Path) -> ParsedDocument:
    if request.parser_backend == "docling":
        return parse_pdf_with_docling(source, output_dir, request.ocr)
    return parse_pdf_with_pymupdf(source, output_dir, request.ocr)


def parse_by_extension(request: ParseRequest, source: Path, output_dir: Path) -> ParsedDocument:
    match request.extension:
        case "pdf":
            return parse_pdf(request, source, output_dir)
        case "docx":
            return parse_docx(source, output_dir, request.ocr)
        case "pptx":
            return parse_pptx(source, output_dir, request.ocr)
        case "txt" | "md":
            return parse_text_file(source, request.extension)
        case "csv":
            return parse_csv(source, output_dir)
        case "xlsx":
            return parse_xlsx(source, output_dir)
        case "json":
            return parse_json(source, output_dir)
    raise ParseError(f"No parser for .{request.extension} files")


def parse_file_to_disk(request: ParseRequest) -> dict[str, object]:
    source = Path(request.source_path)
    output_dir = Path(request.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    remove_previous_output(output_dir)
    parsed = parse_by_extension(request, source, output_dir)
    parsed_path = output_dir / PARSED_DOCUMENT_FILENAME
    parsed_path.write_text(parsed.model_dump_json(indent=2), encoding="utf-8")
    return summarize(parsed, parsed_path).model_dump()
