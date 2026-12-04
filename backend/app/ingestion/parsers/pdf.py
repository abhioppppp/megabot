import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from app.ingestion.ocr import OcrOptions, OcrTally, ocr_pdf_page
from app.ingestion.parsed import (
    BlockSource,
    ParsedDocument,
    ParseError,
    TableRef,
    TextBlock,
)
from app.ingestion.tables import save_table

HEADING_SIZE_RATIO = 1.2
BOLD_HEADING_MIN_SIZE_RATIO = 0.95
MAX_HEADING_CHARACTERS = 120
MAX_HEADING_LEVEL = 3
DEFAULT_BODY_FONT_SIZE = 11.0
BOLD_FONT_FLAG = 16
PAGE_MARGIN_RATIO = 0.1
REPEATED_LINE_MIN_PAGES = 3
REPEATED_LINE_PAGE_SHARE = 0.5
OCR_PAGE_MIN_CHARACTERS = 20
SENTENCE_ENDINGS: tuple[str, ...] = (".", ",", ";", "!", "?")
DOCLING_INSTALL_HINT = "PARSER_BACKEND=docling needs docling. Install it with: uv sync --group docling"

BULLET_PATTERN = re.compile(r"^[\u2022\u25aa\u25cf\u25e6\u2023\u2043\u25a0\u25a1\u27a2\u2713\u2714\u00b7\ufffd\ue000-\uf8ff]+\s*")
PRIVATE_USE_PATTERN = re.compile(r"[\ufffd\ue000-\uf8ff]")
BULLET_ONLY_TEXT = "-"
DIGITS_PATTERN = re.compile(r"\d+")
PAGE_NUMBER_PATTERN = re.compile(r"(^|\bpage\s*)\d+(\s*(of|/)\s*\d+)?$", re.IGNORECASE)
WRAPPED_LINE_RATIO = 0.75

Rectangle = tuple[float, float, float, float]
HeadingStyle = tuple[float, bool]


@dataclass(frozen=True)
class LayoutLine:
    text: str
    font_size: float
    bold: bool
    bbox: Rectangle
    block_index: int
    source: BlockSource = "text"


@dataclass
class PageLayout:
    lines: list[LayoutLine]
    height: float


@dataclass
class Paragraph:
    lines: list[LayoutLine] = field(default_factory=list)

    @property
    def text(self) -> str:
        widest = max(len(line.text) for line in self.lines)
        pieces = [self.lines[0].text]
        for previous, line in zip(self.lines, self.lines[1:], strict=False):
            pieces.append(" " if continues_previous(previous, line, widest) else "\n")
            pieces.append(line.text)
        return "".join(pieces)


def continues_previous(previous: LayoutLine, line: LayoutLine, widest: int) -> bool:
    return len(previous.text) >= widest * WRAPPED_LINE_RATIO and not line.text.startswith(BULLET_ONLY_TEXT + " ")


def table_ref_name(index: int) -> str:
    return f"table_{index}"


def clean_line_text(text: str) -> str:
    without_bullet = BULLET_PATTERN.sub("- ", text.strip())
    cleaned = " ".join(PRIVATE_USE_PATTERN.sub(" ", without_bullet).split())
    return "" if cleaned == BULLET_ONLY_TEXT else cleaned


def span_is_bold(span: dict[str, Any]) -> bool:
    return bool(span.get("flags", 0) & BOLD_FONT_FLAG) or "bold" in str(span.get("font", "")).lower()


def layout_line(line: dict[str, Any], block_index: int) -> LayoutLine | None:
    spans = [span for span in line["spans"] if span["text"].strip()]
    text = clean_line_text("".join(span["text"] for span in line["spans"]))
    if not spans or not text:
        return None
    return LayoutLine(
        text=text,
        font_size=max(span["size"] for span in spans),
        bold=all(span_is_bold(span) for span in spans),
        bbox=tuple(line["bbox"]),
        block_index=block_index,
    )


def layout_lines(page_dict: dict[str, Any]) -> Iterator[LayoutLine]:
    for block_index, block in enumerate(page_dict["blocks"]):
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            parsed = layout_line(line, block_index)
            if parsed is not None:
                yield parsed


def body_font_size(pages: list[PageLayout]) -> float:
    weighted = sorted(
        (line.font_size, len(line.text)) for page in pages for line in page.lines if line.source == "text"
    )
    total = sum(weight for _size, weight in weighted)
    if total == 0:
        return DEFAULT_BODY_FONT_SIZE
    running = 0
    for size, weight in weighted:
        running += weight
        if running * 2 >= total:
            return size
    return weighted[-1][0]


def looks_like_heading_text(text: str) -> bool:
    return (
        len(text) <= MAX_HEADING_CHARACTERS
        and text[:1].isalnum()
        and not text.endswith(SENTENCE_ENDINGS)
    )


def is_heading(line: LayoutLine, body_size: float) -> bool:
    if line.source != "text" or not looks_like_heading_text(line.text):
        return False
    if line.font_size >= body_size * HEADING_SIZE_RATIO:
        return True
    return line.bold and line.font_size >= body_size * BOLD_HEADING_MIN_SIZE_RATIO


def heading_style(line: LayoutLine) -> HeadingStyle:
    return (round(line.font_size, 1), line.bold)


def heading_levels(styles: set[HeadingStyle]) -> dict[HeadingStyle, int]:
    ordered = sorted(styles, key=lambda style: (style[0], style[1]), reverse=True)
    return {style: min(index + 1, MAX_HEADING_LEVEL) for index, style in enumerate(ordered)}


def inside_any(bbox: Rectangle, areas: list[Rectangle]) -> bool:
    center_x = (bbox[0] + bbox[2]) / 2
    center_y = (bbox[1] + bbox[3]) / 2
    return any(area[0] <= center_x <= area[2] and area[1] <= center_y <= area[3] for area in areas)


def in_page_margin(line: LayoutLine, page_height: float) -> bool:
    margin = page_height * PAGE_MARGIN_RATIO
    return line.bbox[3] <= margin or line.bbox[1] >= page_height - margin


def repeated_line_key(text: str) -> str:
    return DIGITS_PATTERN.sub("#", text.lower())


def repeated_line_threshold(page_count: int) -> float:
    if page_count < REPEATED_LINE_MIN_PAGES:
        return page_count
    return max(REPEATED_LINE_MIN_PAGES, page_count * REPEATED_LINE_PAGE_SHARE)


def repeated_margin_lines(pages: list[PageLayout]) -> set[str]:
    if len(pages) < 2:
        return set()
    counts: Counter[str] = Counter()
    for page in pages:
        counts.update(
            {repeated_line_key(line.text) for line in page.lines if in_page_margin(line, page.height)}
        )
    threshold = repeated_line_threshold(len(pages))
    return {key for key, count in counts.items() if count >= threshold}


def is_page_number_line(text: str) -> bool:
    return PAGE_NUMBER_PATTERN.search(text.strip()) is not None


def is_page_furniture(line: LayoutLine, page_height: float, repeated: set[str]) -> bool:
    if not in_page_margin(line, page_height):
        return False
    return repeated_line_key(line.text) in repeated or is_page_number_line(line.text)


def without_repeated_lines(pages: list[PageLayout]) -> list[PageLayout]:
    repeated = repeated_margin_lines(pages)
    return [
        PageLayout(
            lines=[line for line in page.lines if not is_page_furniture(line, page.height, repeated)],
            height=page.height,
        )
        for page in pages
    ]


def page_needs_ocr(lines: list[LayoutLine], tally: OcrTally) -> bool:
    return tally.options.enabled and sum(len(line.text) for line in lines) < OCR_PAGE_MIN_CHARACTERS


def ocr_layout_line(page: Any, tally: OcrTally) -> LayoutLine | None:
    text = ocr_pdf_page(page, tally)
    if not text:
        return None
    return LayoutLine(text=text, font_size=0.0, bold=False, bbox=tuple(page.rect), block_index=0, source="ocr")


def read_page_layout(page: Any, table_areas: list[Rectangle], tally: OcrTally) -> PageLayout:
    lines = [
        line
        for line in layout_lines(page.get_text("dict", sort=True))
        if not inside_any(line.bbox, table_areas)
    ]
    if not table_areas and page_needs_ocr(lines, tally):
        ocr_line = ocr_layout_line(page, tally)
        if ocr_line is not None:
            lines = [ocr_line]
    return PageLayout(lines=lines, height=float(page.rect.height))


def missing_text_warning(ocr_enabled: bool) -> str:
    if ocr_enabled:
        return "No text was found, not even with OCR"
    return "No text was found. The PDF may be scanned; set OCR_ENABLED=true to read it"


def extract_page_tables(page: Any, page_number: int, output_dir: Path, tables: list[TableRef]) -> list[Rectangle]:
    areas: list[Rectangle] = []
    for found in page.find_tables().tables:
        table = save_table(found.to_pandas(), output_dir, table_ref_name(len(tables) + 1), page=page_number)
        if table is not None:
            tables.append(table)
            areas.append(tuple(found.bbox))
    return areas


def parse_pdf_with_pymupdf(path: Path, output_dir: Path, ocr: OcrOptions) -> ParsedDocument:
    try:
        document = pymupdf.open(path)
    except Exception as error:
        raise ParseError(f"The PDF could not be opened: {error}") from error
    with document:
        if document.needs_pass:
            raise ParseError("The PDF is password protected")
        tables: list[TableRef] = []
        tally = OcrTally(options=ocr)
        pages: list[PageLayout] = []
        for page_number, page in enumerate(document.pages(), start=1):
            table_areas = extract_page_tables(page, page_number, output_dir, tables)
            pages.append(read_page_layout(page, table_areas, tally))
        page_count = document.page_count
    blocks = classify_pages(without_repeated_lines(pages))
    warnings = tally.warnings() + ([] if blocks or tables else [missing_text_warning(ocr.enabled)])
    return ParsedDocument(
        source_extension="pdf",
        parser="pymupdf",
        page_count=page_count,
        blocks=blocks,
        tables=tables,
        warnings=warnings,
    )


def paragraphs_and_headings(
    lines: list[LayoutLine], body_size: float
) -> Iterator[LayoutLine | Paragraph]:
    paragraph = Paragraph()
    for line in lines:
        starts_new_block = bool(paragraph.lines) and paragraph.lines[-1].block_index != line.block_index
        if is_heading(line, body_size) or starts_new_block:
            if paragraph.lines:
                yield paragraph
            paragraph = Paragraph()
        if is_heading(line, body_size):
            yield line
        else:
            paragraph.lines.append(line)
    if paragraph.lines:
        yield paragraph


def classify_pages(pages: list[PageLayout]) -> list[TextBlock]:
    body_size = body_font_size(pages)
    levels = heading_levels(
        {heading_style(line) for page in pages for line in page.lines if is_heading(line, body_size)}
    )
    blocks: list[TextBlock] = []
    current_heading: str | None = None
    for page_number, page in enumerate(pages, start=1):
        for item in paragraphs_and_headings(page.lines, body_size):
            if isinstance(item, LayoutLine):
                current_heading = item.text
                blocks.append(
                    TextBlock(
                        kind="heading",
                        text=item.text,
                        page=page_number,
                        heading=item.text,
                        level=levels[heading_style(item)],
                    )
                )
                continue
            blocks.append(
                TextBlock(
                    kind="text",
                    text=item.text,
                    page=page_number,
                    heading=current_heading,
                    source=item.lines[0].source,
                )
            )
    return blocks


def docling_page_number(item: Any) -> int | None:
    provenance = getattr(item, "prov", None) or []
    return getattr(provenance[0], "page_no", None) if provenance else None


def build_docling_converter(ocr_enabled: bool) -> Any:
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
    except ImportError as error:
        raise ParseError(DOCLING_INSTALL_HINT) from error
    options = PdfPipelineOptions(do_ocr=ocr_enabled)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def parse_pdf_with_docling(path: Path, output_dir: Path, ocr: OcrOptions) -> ParsedDocument:
    converter = build_docling_converter(ocr.enabled)
    try:
        document = converter.convert(str(path)).document
    except Exception as error:
        raise ParseError(f"Docling could not convert the PDF: {error}") from error
    blocks: list[TextBlock] = []
    tables: list[TableRef] = []
    current_heading: str | None = None
    for item, _level in document.iterate_items():
        page_number = docling_page_number(item)
        label = str(getattr(item, "label", "")).lower()
        if hasattr(item, "export_to_dataframe"):
            table = save_table(item.export_to_dataframe(), output_dir, table_ref_name(len(tables) + 1), page=page_number)
            if table is not None:
                tables.append(table)
            continue
        text = str(getattr(item, "text", "")).strip()
        if not text:
            continue
        if "title" in label or "section_header" in label:
            current_heading = text
            blocks.append(TextBlock(kind="heading", text=text, page=page_number, heading=text))
        else:
            blocks.append(TextBlock(kind="text", text=text, page=page_number, heading=current_heading))
    page_count = len(getattr(document, "pages", {}) or {}) or None
    return ParsedDocument(
        source_extension="pdf", parser="docling", page_count=page_count, blocks=blocks, tables=tables
    )
