"""Load and chunk stages: validation boundaries, determinism and no content loss."""

import pytest

from app.contracts import PipelineFailure
from app.ingestion.chunk import chunk_text
from app.ingestion.load import load_text, sanitize_filename


@pytest.mark.parametrize("name", ["leave-policy.md", "notes 2026.txt", "a.MD".lower()])
def test_filename_accepts_plain_text_and_markdown(name):
    assert sanitize_filename(name) == name


def test_filename_keeps_only_the_last_path_segment():
    assert sanitize_filename("../../etc/leave.md") == "leave.md"
    assert sanitize_filename("C:\\docs\\policy.txt") == "policy.txt"


@pytest.mark.parametrize("name", ["", "script.exe", ".hidden.md", "no-extension", "x" * 210 + ".md"])
def test_filename_rejects_unsafe_or_unsupported_names(name):
    with pytest.raises(PipelineFailure) as raised:
        sanitize_filename(name)
    assert raised.value.code == "FILENAME_INVALID"


def test_load_normalises_line_endings_and_unicode_and_trims():
    assert load_text("  a\r\nb\rc  ", 100) == "a\nb\nc"


def test_load_size_boundary_is_inclusive():
    exact = "x" * 10
    assert load_text(exact, 10) == exact
    with pytest.raises(PipelineFailure) as raised:
        load_text("x" * 11, 10)
    assert raised.value.code == "DOCUMENT_TOO_LARGE"


@pytest.mark.parametrize("raw", ["   \n\t  ", "bad\x00"])
def test_load_rejects_empty_and_nul_documents(raw):
    with pytest.raises(PipelineFailure) as raised:
        load_text(raw, 1000)
    assert raised.value.code == "DOCUMENT_INVALID"


def test_chunks_respect_the_limit_and_keep_whole_paragraphs_when_they_fit():
    text = "Alpha beta gamma.\n\nDelta epsilon.\n\nZeta eta theta."
    chunks = chunk_text(text, 40)
    assert all(len(chunk) <= 40 for chunk in chunks)
    assert "Alpha beta gamma." in chunks[0]
    assert "Delta epsilon." in " ".join(chunks)


def test_long_paragraph_is_split_on_words_without_losing_words():
    words = [f"word{i}" for i in range(200)]
    chunks = chunk_text(" ".join(words), 60)
    assert all(len(c) <= 60 for c in chunks)
    assert " ".join(chunks).split() == words


def test_a_word_longer_than_the_limit_is_cut_not_dropped():
    chunks = chunk_text("x" * 50, 20)
    assert all(len(c) <= 20 for c in chunks)
    assert "".join(chunks) == "x" * 50


def test_chunking_is_deterministic():
    text = "One two three.\n\n" * 30
    assert chunk_text(text, 50) == chunk_text(text, 50)


def test_empty_input_yields_no_chunks_and_tiny_limits_are_refused():
    assert chunk_text("   ", 100) == []
    with pytest.raises(ValueError):
        chunk_text("abc", 8)
