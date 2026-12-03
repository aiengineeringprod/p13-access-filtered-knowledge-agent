"""Stage 1 - load: validate the pasted text and filename before anything is parsed or stored."""

import re
import unicodedata

from ..contracts import PipelineFailure

FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,199}\.(txt|md)$")


def sanitize_filename(name: str) -> str:
    """Keep the final path segment only. Directory parts from the client are discarded."""
    base = name.replace("\\", "/").split("/")[-1].strip()
    if not FILENAME_PATTERN.fullmatch(base):
        raise PipelineFailure(
            "FILENAME_INVALID", "Filename must be letters, digits, dots or dashes, ending in .txt or .md"
        )
    return base


def load_text(raw: str, max_bytes: int) -> str:
    if "\x00" in raw:
        raise PipelineFailure("DOCUMENT_INVALID", "NUL characters are not accepted")
    if len(raw.encode("utf-8")) > max_bytes:
        raise PipelineFailure("DOCUMENT_TOO_LARGE", f"Documents must be {max_bytes} bytes or smaller")
    normalized = unicodedata.normalize("NFC", raw).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        raise PipelineFailure("DOCUMENT_INVALID", "Document is empty after normalisation")
    return normalized
