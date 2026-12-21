import pytest

from services.chunking import chunk_pages, split_text
from services.extraction.base import PageText


def test_short_text_single_chunk():
    assert split_text("Hello world.", 1000, 100) == ["Hello world."]


def test_chunks_respect_size_and_cover_all_words():
    text = "\n\n".join(f"Paragraph {i}. " + "lorem ipsum dolor sit amet " * 10 for i in range(30))
    chunks = split_text(text, 400, 60)
    assert len(chunks) > 5
    assert all(len(c) <= 400 for c in chunks)
    joined = " ".join(chunks)
    for i in range(30):
        assert f"Paragraph {i}." in joined


def test_chunks_overlap():
    words = [f"w{i}" for i in range(400)]
    chunks = split_text(" ".join(words), 300, 80)
    for a, b in zip(chunks, chunks[1:]):
        assert set(a.split()[-3:]) & set(b.split()[:20])


def test_no_whitespace_text_terminates():
    chunks = split_text("a" * 5000, 500, 100)
    assert all(len(c) <= 500 for c in chunks)
    assert len(chunks) >= 10


def test_prefers_paragraph_boundary():
    text = ("x" * 700) + "\n\n" + ("y" * 700)
    chunks = split_text(text, 1000, 0)
    assert chunks[0] == "x" * 700


def test_pages_keep_numbers():
    pages = [PageText(1, "first page text " * 5), PageText(2, ""), PageText(3, "third page text " * 5)]
    result = chunk_pages(pages, 200, 20)
    assert [c.page_number for c in result] == [1, 3]


def test_invalid_chunk_size():
    with pytest.raises(ValueError):
        split_text("abc", 10, 0)
