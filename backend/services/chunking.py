"""Split extracted text into overlapping chunks, keeping page numbers."""
import re
from dataclasses import dataclass
from typing import Iterable, List, Optional

_SEPARATORS = ("\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ")


@dataclass(frozen=True)
class Chunk:
    page_number: Optional[int]
    text: str


def normalize(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_text(text, chunk_size=1000, overlap=150):
    """Split one text into chunks of at most `chunk_size` characters.

    Prefers to cut at paragraph / sentence / word boundaries and repeats `overlap`
    characters between neighbouring chunks so context is not lost at the seams.
    """
    if chunk_size < 100:
        raise ValueError("chunk_size must be at least 100")
    overlap = max(0, min(overlap, chunk_size // 2))

    text = normalize(text)
    n = len(text)
    chunks, start = [], 0
    while start < n:
        end = min(start + chunk_size, n)
        if end < n:
            window_start = start + int(chunk_size * 0.6)
            for sep in _SEPARATORS:
                idx = text.rfind(sep, window_start, end)
                if idx != -1:
                    end = idx + len(sep)
                    break
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        next_start = max(end - overlap, start + 1)
        if next_start > 0 and not text[next_start - 1].isspace():
            space = text.find(" ", next_start, end)
            if space != -1:
                next_start = space + 1
        start = max(next_start, start + 1)
    return chunks


def chunk_pages(pages: Iterable, chunk_size=1000, overlap=150) -> List[Chunk]:
    """`pages` is an iterable of objects with `.number` and `.text` (see PageText)."""
    result = []
    for page in pages:
        for piece in split_text(page.text, chunk_size, overlap):
            result.append(Chunk(page.number, piece))
    return result
