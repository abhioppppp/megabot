import re
from pathlib import Path

from app.ingestion.parsed import ParsedDocument, ParseError, TextBlock

TEXT_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "cp1252", "latin-1")
MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")


def read_text(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    for encoding in TEXT_ENCODINGS:
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise ParseError("The text file is not in a readable encoding")


def paragraphs(text: str) -> list[str]:
    return [part.strip() for part in PARAGRAPH_BREAK.split(text) if part.strip()]


def plain_text_blocks(text: str) -> list[TextBlock]:
    return [TextBlock(kind="text", text=paragraph) for paragraph in paragraphs(text)]


def markdown_blocks(text: str) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    current_heading: str | None = None
    pending: list[str] = []

    def flush_pending() -> None:
        for paragraph in paragraphs("\n".join(pending)):
            blocks.append(TextBlock(kind="text", text=paragraph, heading=current_heading))
        pending.clear()

    for line in text.splitlines():
        match = MARKDOWN_HEADING.match(line)
        if match is None:
            pending.append(line)
            continue
        flush_pending()
        current_heading = match.group(2)
        blocks.append(TextBlock(kind="heading", text=current_heading, heading=current_heading))
    flush_pending()
    return blocks


def parse_text_file(path: Path, extension: str) -> ParsedDocument:
    text, encoding = read_text(path)
    blocks = markdown_blocks(text) if extension == "md" else plain_text_blocks(text)
    warnings = [] if encoding == "utf-8-sig" else [f"Decoded as {encoding}"]
    return ParsedDocument(source_extension=extension, parser="text", blocks=blocks, warnings=warnings)
