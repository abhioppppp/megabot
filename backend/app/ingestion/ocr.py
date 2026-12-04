from dataclasses import dataclass
from functools import cache
from typing import Any

import pymupdf

PDF_OCR_DPI = 200
LINE_GROUPING_RATIO = 0.5


@dataclass(frozen=True)
class OcrOptions:
    enabled: bool
    min_confidence: float
    max_images: int
    min_image_side: int


@dataclass(frozen=True)
class OcrBox:
    text: str
    left: float
    top: float
    bottom: float

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return self.bottom - self.top


@dataclass
class OcrTally:
    options: OcrOptions
    attempted: int = 0
    with_text: int = 0
    skipped_small: int = 0
    skipped_unreadable: int = 0
    skipped_over_limit: int = 0

    def warnings(self) -> list[str]:
        messages: list[str] = []
        if self.attempted:
            messages.append(f"OCR read text from {self.with_text} of {self.attempted} images")
        if self.skipped_unreadable:
            messages.append(f"OCR skipped {self.skipped_unreadable} images in formats it cannot read")
        if self.skipped_over_limit:
            messages.append(
                f"OCR stopped after {self.options.max_images} images; {self.skipped_over_limit} were not read"
            )
        return messages


@cache
def ocr_engine() -> Any:
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def boxes_from_result(result: Any, min_confidence: float) -> list[OcrBox]:
    boxes: list[OcrBox] = []
    for points, text, score in result or []:
        if float(score) < min_confidence or not str(text).strip():
            continue
        ys = [point[1] for point in points]
        xs = [point[0] for point in points]
        boxes.append(OcrBox(text=str(text).strip(), left=min(xs), top=min(ys), bottom=max(ys)))
    return boxes


def group_into_lines(boxes: list[OcrBox]) -> list[list[OcrBox]]:
    lines: list[list[OcrBox]] = []
    for box in sorted(boxes, key=lambda item: item.center_y):
        current = lines[-1] if lines else None
        if current is not None:
            anchor = current[0]
            if abs(box.center_y - anchor.center_y) <= max(anchor.height, box.height) * LINE_GROUPING_RATIO:
                current.append(box)
                continue
        lines.append([box])
    return [sorted(line, key=lambda item: item.left) for line in lines]


def text_from_boxes(boxes: list[OcrBox]) -> str:
    return "\n".join(" ".join(box.text for box in line) for line in group_into_lines(boxes))


def ocr_png(png: bytes, min_confidence: float) -> str:
    result, _elapsed = ocr_engine()(png)
    return text_from_boxes(boxes_from_result(result, min_confidence))


def normalized_png(image_bytes: bytes) -> tuple[bytes, int, int]:
    pixmap = pymupdf.Pixmap(image_bytes)
    if pixmap.colorspace is not None and pixmap.colorspace.n not in (1, 3):
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
    if pixmap.alpha:
        pixmap = pymupdf.Pixmap(pixmap, 0)
    return pixmap.tobytes("png"), pixmap.width, pixmap.height


def ocr_image(image_bytes: bytes, tally: OcrTally) -> str:
    if tally.attempted >= tally.options.max_images:
        tally.skipped_over_limit += 1
        return ""
    try:
        png, width, height = normalized_png(image_bytes)
    except (pymupdf.mupdf.FzErrorBase, ValueError, RuntimeError):
        tally.skipped_unreadable += 1
        return ""
    if min(width, height) < tally.options.min_image_side:
        tally.skipped_small += 1
        return ""
    tally.attempted += 1
    text = ocr_png(png, tally.options.min_confidence)
    if text:
        tally.with_text += 1
    return text


def ocr_pdf_page(page: Any, tally: OcrTally) -> str:
    if tally.attempted >= tally.options.max_images:
        tally.skipped_over_limit += 1
        return ""
    tally.attempted += 1
    png = page.get_pixmap(dpi=PDF_OCR_DPI).tobytes("png")
    text = ocr_png(png, tally.options.min_confidence)
    if text:
        tally.with_text += 1
    return text
