"""Stage 2 - chunk: pack paragraphs into chunks of at most `max_chars` characters.

Paragraphs stay whole when they fit. A paragraph longer than the limit is split on word
boundaries, and a single word longer than the limit is cut. The output is deterministic,
so re-ingesting identical text produces identical chunks and an identical content hash.
"""

import re

PARAGRAPH_SPLIT = re.compile(r"\n\s*\n")


def chunk_text(text: str, max_chars: int) -> list[str]:
    if max_chars < 16:
        raise ValueError("max_chars must be at least 16")
    chunks: list[str] = []
    current = ""
    for paragraph in (p.strip() for p in PARAGRAPH_SPLIT.split(text)):
        if not paragraph:
            continue
        for piece in _pieces(paragraph, max_chars):
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= max_chars:
                current = candidate
                continue
            if current:
                chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


def _pieces(paragraph: str, max_chars: int) -> list[str]:
    if len(paragraph) <= max_chars:
        return [paragraph]
    pieces: list[str] = []
    line = ""
    for word in paragraph.split():
        while len(word) > max_chars:
            if line:
                pieces.append(line)
                line = ""
            pieces.append(word[:max_chars])
            word = word[max_chars:]
        candidate = f"{line} {word}" if line else word
        if len(candidate) <= max_chars:
            line = candidate
        else:
            pieces.append(line)
            line = word
    if line:
        pieces.append(line)
    return pieces
