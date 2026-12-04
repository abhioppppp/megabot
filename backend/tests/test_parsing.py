import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from app.ingestion.ocr import OcrOptions
from app.ingestion.parsed import ParsedDocument, ParseRequest, load_parsed_document
from app.ingestion.parsers.pdf import clean_line_text
from app.ingestion.parsing import parse_file_to_disk
from tests.ingestion_files import (
    OCR_PHRASE,
    PDF_SECOND_PAGE_TEXT,
    PDF_TITLE,
    RESUME_FOOTER,
    text_image_png,
    tiny_png,
    write_csv,
    write_docx,
    write_picture_docx,
    write_picture_pptx,
    write_scanned_pdf,
    write_styled_pdf,
    write_text_pdf,
    write_two_page_report,
    write_two_sheet_xlsx,
)

OCR_OFF = OcrOptions(enabled=False, min_confidence=0.5, max_images=100, min_image_side=64)
OCR_ON = OcrOptions(enabled=True, min_confidence=0.5, max_images=100, min_image_side=64)


def parse_in_process(source: Path, extension: str, ocr: OcrOptions | None = None) -> ParsedDocument:
    output_dir = source.parent / "out"
    parse_file_to_disk(
        ParseRequest(
            source_path=str(source),
            output_dir=str(output_dir),
            extension=extension,
            parser_backend="pymupdf",
            ocr=ocr or OCR_OFF,
        )
    )
    return load_parsed_document(output_dir)


def read_table(source: Path, parsed: ParsedDocument, index: int) -> pd.DataFrame:
    return pd.read_parquet(source.parent / "out" / parsed.tables[index].path)


def test_pdf_blocks_have_pages_and_headings(tmp_path: Path) -> None:
    source = write_text_pdf(tmp_path / "report.pdf")

    parsed = parse_in_process(source, "pdf")

    assert parsed.parser == "pymupdf"
    assert parsed.page_count == 2
    headings = [block for block in parsed.blocks if block.kind == "heading"]
    assert [(block.text, block.page) for block in headings] == [(PDF_TITLE, 1)]
    body = [block for block in parsed.blocks if block.kind == "text"]
    assert all(block.heading == PDF_TITLE for block in body)
    assert any("Revenue grew" in block.text and block.page == 1 for block in body)
    assert any(PDF_SECOND_PAGE_TEXT in block.text and block.page == 2 for block in body)


def test_docx_keeps_heading_structure_and_tables(tmp_path: Path) -> None:
    source = write_docx(tmp_path / "guide.docx")

    parsed = parse_in_process(source, "docx")

    assert [block.text for block in parsed.blocks if block.kind == "heading"] == ["Introduction", "Pricing"]
    pricing_text = next(block for block in parsed.blocks if block.text.startswith("Prices are"))
    assert pricing_text.heading == "Pricing"
    assert len(parsed.tables) == 1
    table = read_table(source, parsed, 0)
    assert list(table.columns) == ["Plan", "Price"]
    assert table["Plan"].tolist() == ["Basic", "Pro"]


def test_csv_becomes_one_sheet(tmp_path: Path) -> None:
    source = write_csv(tmp_path / "cities.csv")

    parsed = parse_in_process(source, "csv")

    assert parsed.blocks == []
    assert [(table.name, table.rows, table.columns) for table in parsed.tables] == [
        ("sheet_1", 3, ["city", "population"])
    ]
    assert read_table(source, parsed, 0)["population"].tolist() == [2100000, 3600000, 3300000]


def test_xlsx_keeps_every_sheet(tmp_path: Path) -> None:
    source = write_two_sheet_xlsx(tmp_path / "workbook.xlsx")

    parsed = parse_in_process(source, "xlsx")

    assert [(table.sheet, table.rows) for table in parsed.tables] == [("Sales", 2), ("Staff", 3)]
    assert list(read_table(source, parsed, 1).columns) == ["name", "team"]


def test_markdown_headings_and_plain_text(tmp_path: Path) -> None:
    markdown = tmp_path / "notes.md"
    markdown.write_text("# Setup\n\nInstall the tools.\n\n## Usage\n\nRun the app.\n", encoding="utf-8")
    plain = tmp_path / "plain.txt"
    plain.write_text("First paragraph.\n\nSecond paragraph.", encoding="utf-8")

    parsed_markdown = parse_in_process(markdown, "md")
    parsed_plain = parse_in_process(plain, "txt")

    assert [(block.kind, block.text, block.heading) for block in parsed_markdown.blocks] == [
        ("heading", "Setup", "Setup"),
        ("text", "Install the tools.", "Setup"),
        ("heading", "Usage", "Usage"),
        ("text", "Run the app.", "Usage"),
    ]
    assert [block.text for block in parsed_plain.blocks] == ["First paragraph.", "Second paragraph."]


def test_json_records_become_sheets_and_other_json_stays_text(tmp_path: Path) -> None:
    records = tmp_path / "records.json"
    records.write_text(json.dumps({"users": [{"id": 1}, {"id": 2}], "teams": [{"name": "x"}]}), encoding="utf-8")
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config = config_dir / "config.json"
    config.write_text(json.dumps({"debug": True, "level": 3}), encoding="utf-8")

    parsed_records = parse_in_process(records, "json")
    parsed_config = parse_in_process(config, "json")

    assert [(table.sheet, table.rows) for table in parsed_records.tables] == [("users", 2), ("teams", 1)]
    assert parsed_config.tables == []
    assert '"debug": true' in parsed_config.blocks[0].text


def test_reparsing_replaces_previous_output(tmp_path: Path) -> None:
    source = write_two_sheet_xlsx(tmp_path / "workbook.xlsx")
    parse_in_process(source, "xlsx")
    write_csv(source.with_suffix(".csv"))

    parsed = parse_in_process(source.with_suffix(".csv"), "csv")

    assert sorted(path.name for path in (tmp_path / "out").glob("*.parquet")) == ["sheet_1.parquet"]
    assert len(parsed.tables) == 1


def test_parse_runs_in_a_spawned_process(tmp_path: Path) -> None:
    source = write_csv(tmp_path / "cities.csv")
    request = ParseRequest(
        source_path=str(source),
        output_dir=str(tmp_path / "out"),
        extension="csv",
        parser_backend="pymupdf",
        ocr=OCR_OFF,
    )

    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as pool:
        summary = pool.submit(parse_file_to_disk, request).result(timeout=120)

    assert summary["table_count"] == 1
    assert Path(str(summary["parsed_path"])).is_file()


def ocr_blocks_of(parsed: ParsedDocument) -> list[str]:
    return [block.text for block in parsed.blocks if block.source == "ocr"]


def test_scanned_pdf_page_is_read_with_ocr(tmp_path: Path) -> None:
    source = write_scanned_pdf(tmp_path / "scan.pdf")

    parsed = parse_in_process(source, "pdf", OCR_ON)

    ocr_texts = ocr_blocks_of(parsed)
    assert len(ocr_texts) == 1
    assert OCR_PHRASE in " ".join(ocr_texts[0].split())
    assert parsed.blocks[0].page == 1
    assert "OCR read text from 1 of 1 images" in parsed.warnings


def test_scanned_pdf_without_ocr_warns(tmp_path: Path) -> None:
    source = write_scanned_pdf(tmp_path / "scan.pdf")

    parsed = parse_in_process(source, "pdf")

    assert parsed.blocks == []
    assert any("OCR_ENABLED" in warning for warning in parsed.warnings)


def test_text_pdf_skips_ocr(tmp_path: Path) -> None:
    source = write_text_pdf(tmp_path / "report.pdf")

    parsed = parse_in_process(source, "pdf", OCR_ON)

    assert ocr_blocks_of(parsed) == []
    assert parsed.warnings == []


def test_pptx_picture_is_read_under_the_slide_title(tmp_path: Path) -> None:
    source = write_picture_pptx(tmp_path / "deck.pptx", text_image_png())

    parsed = parse_in_process(source, "pptx", OCR_ON)

    ocr_block = next(block for block in parsed.blocks if block.source == "ocr")
    assert OCR_PHRASE in " ".join(ocr_block.text.split())
    assert ocr_block.page == 1
    assert ocr_block.heading == "Billing"


def test_docx_image_is_read_after_its_paragraph(tmp_path: Path) -> None:
    source = write_picture_docx(tmp_path / "receipts.docx", text_image_png())

    parsed = parse_in_process(source, "docx", OCR_ON)

    assert parsed.blocks[-1].source == "ocr"
    assert OCR_PHRASE in " ".join(parsed.blocks[-1].text.split())
    assert parsed.blocks[-1].heading == "Receipts"


def test_tiny_images_are_skipped(tmp_path: Path) -> None:
    source = write_picture_docx(tmp_path / "icon.docx", tiny_png())

    parsed = parse_in_process(source, "docx", OCR_ON)

    assert ocr_blocks_of(parsed) == []
    assert parsed.warnings == []


def test_ocr_stops_at_the_image_limit(tmp_path: Path) -> None:
    source = write_picture_docx(tmp_path / "receipts.docx", text_image_png())
    limited = OcrOptions(enabled=True, min_confidence=0.5, max_images=0, min_image_side=64)

    parsed = parse_in_process(source, "docx", limited)

    assert ocr_blocks_of(parsed) == []
    assert any("stopped after 0 images" in warning for warning in parsed.warnings)


def test_pdf_bold_lines_at_body_size_become_headings(tmp_path: Path) -> None:
    source = write_styled_pdf(tmp_path / "resume.pdf")

    parsed = parse_in_process(source, "pdf")

    headings = [(block.text, block.level) for block in parsed.blocks if block.kind == "heading"]
    assert headings == [("Experience 1", 1), ("Experience 2", 1), ("Experience 3", 1)]
    first_body = next(block for block in parsed.blocks if block.kind == "text")
    assert first_body.heading == "Experience 1"


def test_pdf_bullets_are_cleaned_and_repeated_footers_dropped(tmp_path: Path) -> None:
    source = write_styled_pdf(tmp_path / "resume.pdf")

    parsed = parse_in_process(source, "pdf")

    text = "\n".join(block.text for block in parsed.blocks)
    assert "- Built data pipelines for reporting teams" in text
    assert "•" not in text
    assert RESUME_FOOTER not in text


def test_docx_headings_carry_levels(tmp_path: Path) -> None:
    source = write_docx(tmp_path / "guide.docx")

    parsed = parse_in_process(source, "docx")

    assert [block.level for block in parsed.blocks if block.kind == "heading"] == [1, 2]


def test_private_use_bullet_glyphs_become_dashes() -> None:
    assert clean_line_text("\uf0b7  Managed   a team of five") == "- Managed a team of five"


def test_wrapped_pdf_lines_join_into_one_paragraph_and_page_footers_drop(tmp_path: Path) -> None:
    source = write_two_page_report(tmp_path / "report.pdf")

    parsed = parse_in_process(source, "pdf")

    text = "\n".join(block.text for block in parsed.blocks)
    assert "rooftops and gardens offer bees a rich and varied diet all year" in text
    assert "- Shade the hive in summer" in text
    assert "Field Guide - page" not in text
