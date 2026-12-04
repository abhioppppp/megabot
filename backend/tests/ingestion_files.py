import io
from pathlib import Path

import docx
import pandas as pd
import pymupdf
from docx.shared import Inches
from pptx import Presentation
from pptx.util import Inches as SlideInches

PDF_TITLE = "Quarterly Report"
PDF_BODY_LINES: tuple[str, ...] = (
    "Revenue grew steadily across all regions this quarter.",
    "Operating costs stayed flat compared with the previous period.",
    "The team expects similar results in the next quarter.",
)
PDF_SECOND_PAGE_TEXT = "Appendix notes are listed on the second page."


def write_text_pdf(path: Path) -> Path:
    document = pymupdf.open()
    first_page = document.new_page()
    first_page.insert_text((72, 80), PDF_TITLE, fontsize=22)
    for index, line in enumerate(PDF_BODY_LINES):
        first_page.insert_text((72, 130 + index * 18), line, fontsize=11)
    second_page = document.new_page()
    second_page.insert_text((72, 80), PDF_SECOND_PAGE_TEXT, fontsize=11)
    document.save(path)
    document.close()
    return path


def write_docx(path: Path) -> Path:
    document = docx.Document()
    document.add_heading("Introduction", level=1)
    document.add_paragraph("This document explains the onboarding process.")
    document.add_heading("Pricing", level=2)
    document.add_paragraph("Prices are listed in the table below.")
    table = document.add_table(rows=3, cols=2)
    for row_index, row in enumerate((("Plan", "Price"), ("Basic", "10"), ("Pro", "25"))):
        for column_index, value in enumerate(row):
            table.cell(row_index, column_index).text = value
    document.save(str(path))
    return path


def write_csv(path: Path) -> Path:
    path.write_text("city,population\nParis,2100000\nBerlin,3600000\nMadrid,3300000\n", encoding="utf-8")
    return path


def write_two_sheet_xlsx(path: Path) -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame({"product": ["A", "B"], "units": [3, 5]}).to_excel(writer, sheet_name="Sales", index=False)
        pd.DataFrame({"name": ["Ana", "Ben", "Cy"], "team": ["x", "y", "x"]}).to_excel(
            writer, sheet_name="Staff", index=False
        )
    return path


OCR_PHRASE = "INVOICE TOTAL 4200"


def text_image_png(text: str = OCR_PHRASE) -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=420, height=90)
    page.insert_text((20, 55), text, fontsize=28)
    png = page.get_pixmap(dpi=150).tobytes("png")
    document.close()
    return png


def tiny_png() -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=12, height=12)
    png = page.get_pixmap(dpi=72).tobytes("png")
    document.close()
    return png


def write_scanned_pdf(path: Path) -> Path:
    document = pymupdf.open()
    page = document.new_page(width=420, height=90)
    page.insert_image(page.rect, stream=text_image_png())
    document.save(path)
    document.close()
    return path


def write_picture_pptx(path: Path, image: bytes) -> Path:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Billing"
    slide.shapes.add_picture(io.BytesIO(image), SlideInches(1), SlideInches(2), width=SlideInches(6))
    presentation.save(str(path))
    return path


def write_picture_docx(path: Path, image: bytes) -> Path:
    document = docx.Document()
    document.add_heading("Receipts", level=1)
    document.add_paragraph("The scanned receipt follows.")
    document.add_picture(io.BytesIO(image), width=Inches(4))
    document.save(str(path))
    return path


RESUME_FOOTER = "Confidential resume page"


def write_styled_pdf(path: Path, pages: int = 3) -> Path:
    document = pymupdf.open()
    for page_number in range(1, pages + 1):
        page = document.new_page()
        page.insert_text((72, 140), f"Experience {page_number}", fontsize=13, fontname="hebo")
        page.insert_text((72, 164), "\u2022 Built data pipelines for reporting teams", fontsize=11, fontname="helv")
        page.insert_text((72, 182), "Led the migration of the billing service to a new stack.", fontsize=11)
        page.insert_text((72, 780), f"{RESUME_FOOTER} {page_number}", fontsize=9)
    document.save(path)
    document.close()
    return path


PROSE_SENTENCES: tuple[str, ...] = (
    "The research team studied how river otters share food across family groups.",
    "Observations ran for three summers along a quiet stretch of the northern river.",
    "Young otters learned to crack shellfish by watching older siblings at the bank.",
    "Adults rarely competed for food and often left part of a catch for the pups.",
    "The study suggests that cooperation matters more than strength in otter families.",
)
TABLE_ROWS: tuple[tuple[str, str, str], ...] = (
    ("Site", "Otters", "Year"),
    ("North bank", "12", "2023"),
    ("East bend", "7", "2024"),
    ("Mill pond", "9", "2025"),
)


def insert_paragraphs(page: pymupdf.Page, top: float, paragraphs: int) -> float:
    position = top
    for index in range(paragraphs):
        for sentence in PROSE_SENTENCES:
            page.insert_text((72, position), f"{sentence[:-1]} in season {index + 1}.", fontsize=10)
            position += 14
        position += 8
    return position


def write_prose_pdf(path: Path) -> Path:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 90), "Otter Field Notes", fontsize=20)
    insert_paragraphs(page, 130, 4)
    document.save(path)
    document.close()
    return path


def draw_table(page: pymupdf.Page, top: float) -> None:
    widths = (180.0, 100.0, 100.0)
    row_height = 22.0
    for row_index, row in enumerate(TABLE_ROWS):
        left = 72.0
        for width, value in zip(widths, row, strict=True):
            cell = pymupdf.Rect(left, top + row_index * row_height, left + width, top + (row_index + 1) * row_height)
            page.draw_rect(cell, color=(0, 0, 0), width=0.8)
            page.insert_text((cell.x0 + 4, cell.y1 - 7), value, fontsize=10)
            left += width


def write_table_and_prose_pdf(path: Path) -> Path:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 90), "Otter Survey", fontsize=20)
    bottom = insert_paragraphs(page, 130, 3)
    draw_table(page, bottom + 10)
    second = document.new_page()
    insert_paragraphs(second, 90, 3)
    document.save(path)
    document.close()
    return path


def write_messy_xlsx(path: Path) -> Path:
    rows = [
        ["Quarterly summary prepared by finance", None, None, None],
        [None, None, None, None],
        ["See notes", None, "draft", None],
        [None, "5", None, None],
        ["Totals pending review", None, None, "?"],
    ]
    pd.DataFrame(rows[1:], columns=rows[0]).to_excel(path, sheet_name="Summary", index=False)
    return path


def write_single_column_csv(path: Path) -> Path:
    industries = ["Accounting/Finance", "Aerospace/Aviation", "Banking/Mortgage", "Healthcare", "Retail"]
    path.write_text("Industry\n" + "\n".join(industries) + "\n", encoding="utf-8")
    return path


def write_two_page_report(path: Path) -> Path:
    document = pymupdf.open()
    for page_number in (1, 2):
        page = document.new_page()
        page.insert_text((72, 120), "City rooftops and gardens offer bees a rich and varied diet", fontsize=11)
        page.insert_text((72, 135), "all year.", fontsize=11)
        page.insert_text((72, 150), "- Shade the hive in summer", fontsize=11)
        page.insert_text((72, 812), f"Urban Beekeeping Field Guide - page {page_number}", fontsize=8)
    document.save(path)
    document.close()
    return path
