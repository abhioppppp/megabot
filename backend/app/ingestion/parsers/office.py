from collections.abc import Iterator
from pathlib import Path
from typing import Any

import docx
from docx.document import Document as WordDocument
from docx.oxml.ns import qn
from docx.table import Table as WordTable
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.ingestion.ocr import OcrOptions, OcrTally, ocr_image
from app.ingestion.parsed import ParsedDocument, ParseError, TableRef, TextBlock
from app.ingestion.tables import frame_from_rows, save_table

WORD_HEADING_STYLE_PREFIXES: tuple[str, ...] = ("Heading", "Title")


def table_ref_name(index: int) -> str:
    return f"table_{index}"


def word_body_items(document: WordDocument) -> Iterator[Paragraph | WordTable]:
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield WordTable(child, document)


def is_word_heading(paragraph: Paragraph) -> bool:
    style_name = paragraph.style.name if paragraph.style is not None else ""
    return style_name.startswith(WORD_HEADING_STYLE_PREFIXES)


def word_heading_level(paragraph: Paragraph) -> int:
    style_name = paragraph.style.name if paragraph.style is not None else ""
    digits = "".join(character for character in style_name if character.isdigit())
    return int(digits) if digits else 1


def word_table_rows(table: WordTable) -> list[list[str]]:
    return [[cell.text.strip() for cell in row.cells] for row in table.rows]


def paragraph_image_blobs(paragraph: Paragraph, document: WordDocument) -> Iterator[bytes]:
    related_parts = document.part.related_parts
    for relationship_id in paragraph._element.xpath(".//a:blip/@r:embed"):
        part = related_parts.get(relationship_id)
        blob = getattr(part, "blob", None)
        if blob:
            yield blob


def ocr_blocks(
    blobs: Iterator[bytes], tally: OcrTally, heading: str | None, page: int | None = None
) -> list[TextBlock]:
    if not tally.options.enabled:
        return []
    texts = (ocr_image(blob, tally) for blob in blobs)
    return [TextBlock(kind="text", text=text, page=page, heading=heading, source="ocr") for text in texts if text]


def parse_docx(path: Path, output_dir: Path, ocr: OcrOptions) -> ParsedDocument:
    try:
        document = docx.Document(str(path))
    except Exception as error:
        raise ParseError(f"The Word document could not be opened: {error}") from error
    blocks: list[TextBlock] = []
    tables: list[TableRef] = []
    tally = OcrTally(options=ocr)
    current_heading: str | None = None
    for item in word_body_items(document):
        if isinstance(item, WordTable):
            table = save_table(frame_from_rows(word_table_rows(item)), output_dir, table_ref_name(len(tables) + 1))
            if table is not None:
                tables.append(table)
            continue
        text = item.text.strip()
        if text and is_word_heading(item):
            current_heading = text
            blocks.append(TextBlock(kind="heading", text=text, heading=text, level=word_heading_level(item)))
        elif text:
            blocks.append(TextBlock(kind="text", text=text, heading=current_heading))
        blocks.extend(ocr_blocks(paragraph_image_blobs(item, document), tally, current_heading))
    return ParsedDocument(
        source_extension="docx", parser="python-docx", blocks=blocks, tables=tables, warnings=tally.warnings()
    )


def flatten_shapes(shapes: Any) -> Iterator[Any]:
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from flatten_shapes(shape.shapes)
        else:
            yield shape


def slide_title(slide: Any) -> str | None:
    title_shape = slide.shapes.title
    if title_shape is None or not title_shape.has_text_frame:
        return None
    return title_shape.text_frame.text.strip() or None


def pptx_table_rows(shape: Any) -> list[list[str]]:
    return [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]


def picture_blob(shape: Any) -> bytes | None:
    try:
        return shape.image.blob
    except (AttributeError, KeyError, ValueError):
        return None


def parse_pptx(path: Path, output_dir: Path, ocr: OcrOptions) -> ParsedDocument:
    try:
        presentation = Presentation(str(path))
    except Exception as error:
        raise ParseError(f"The PowerPoint file could not be opened: {error}") from error
    blocks: list[TextBlock] = []
    tables: list[TableRef] = []
    tally = OcrTally(options=ocr)
    slide_count = 0
    for slide_number, slide in enumerate(presentation.slides, start=1):
        slide_count = slide_number
        title = slide_title(slide)
        title_shape_id = slide.shapes.title.shape_id if slide.shapes.title is not None else None
        if title is not None:
            blocks.append(TextBlock(kind="heading", text=title, page=slide_number, heading=title, level=1))
        for shape in flatten_shapes(slide.shapes):
            if getattr(shape, "has_table", False):
                frame = frame_from_rows(pptx_table_rows(shape))
                table = save_table(frame, output_dir, table_ref_name(len(tables) + 1), page=slide_number)
                if table is not None:
                    tables.append(table)
                continue
            blob = picture_blob(shape)
            if blob is not None:
                blocks.extend(ocr_blocks(iter([blob]), tally, title, page=slide_number))
                continue
            if not shape.has_text_frame or shape.shape_id == title_shape_id:
                continue
            text = shape.text_frame.text.strip()
            if text:
                blocks.append(TextBlock(kind="text", text=text, page=slide_number, heading=title))
    return ParsedDocument(
        source_extension="pptx",
        parser="python-pptx",
        page_count=slide_count,
        blocks=blocks,
        tables=tables,
        warnings=tally.warnings(),
    )
