import hashlib
import zipfile
from pathlib import Path

import magic

ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {"pdf", "docx", "pptx", "txt", "md", "csv", "xlsx", "json"}
)

TEXT_EXTENSIONS: frozenset[str] = frozenset({"txt", "md", "csv", "json"})

OFFICE_MIME_TYPES: dict[str, str] = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

OFFICE_PART_PREFIXES: dict[str, str] = {"docx": "word/", "pptx": "ppt/", "xlsx": "xl/"}

ZIP_MIME_TYPE = "application/zip"
UNKNOWN_BINARY_MIME_TYPE = "application/octet-stream"
PDF_MIME_TYPE = "application/pdf"
JSON_MIME_TYPE = "application/json"
SNIFF_BYTES = 8192
HASH_CHUNK_BYTES = 1024 * 1024
ALLOWED_TEXT_CONTROL_BYTES: frozenset[int] = frozenset({9, 10, 12, 13})


class FileRejected(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def extension_of(filename: str) -> str:
    return Path(filename).suffix.lower().lstrip(".")


def require_allowed_extension(filename: str) -> str:
    extension = extension_of(filename)
    if extension not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        shown = f".{extension}" if extension else "no extension"
        raise FileRejected("unsupported_type", f"Files with {shown} are not supported. Allowed: {allowed}")
    return extension


def sniff_mime_type(path: Path) -> str:
    return str(magic.from_buffer(read_head(path), mime=True))


def read_head(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(SNIFF_BYTES)


def looks_like_text(head: bytes) -> bool:
    return not any(byte < 32 and byte not in ALLOWED_TEXT_CONTROL_BYTES for byte in head)


def zip_contains_part(path: Path, prefix: str) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return any(name.startswith(prefix) for name in archive.namelist())
    except zipfile.BadZipFile:
        return False


def mime_matches_extension(path: Path, extension: str, mime_type: str) -> bool:
    if extension == "pdf":
        return mime_type == PDF_MIME_TYPE
    if extension in OFFICE_MIME_TYPES:
        if mime_type not in {OFFICE_MIME_TYPES[extension], ZIP_MIME_TYPE, UNKNOWN_BINARY_MIME_TYPE}:
            return False
        return zip_contains_part(path, OFFICE_PART_PREFIXES[extension])
    if extension in TEXT_EXTENSIONS:
        if mime_type.startswith("text/") or (extension == "json" and mime_type == JSON_MIME_TYPE):
            return True
        return mime_type == UNKNOWN_BINARY_MIME_TYPE and looks_like_text(read_head(path))
    return False


def require_matching_content(path: Path, extension: str) -> str:
    mime_type = sniff_mime_type(path)
    if not mime_matches_extension(path, extension, mime_type):
        raise FileRejected(
            "content_mismatch",
            f"The file content ({mime_type}) does not match its .{extension} extension",
        )
    return mime_type


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()
