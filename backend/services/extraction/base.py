from dataclasses import dataclass, field
from typing import List, Optional


class ExtractionError(Exception):
    """Raised with a user-safe message when text cannot be extracted."""


@dataclass(frozen=True)
class PageText:
    number: Optional[int]  # 1-based page number; None when the format has no pages
    text: str


@dataclass
class ExtractionResult:
    pages: List[PageText] = field(default_factory=list)
    page_count: Optional[int] = None  # real page count (PDF only)

    @property
    def total_chars(self):
        return sum(len(p.text) for p in self.pages)

    @property
    def has_text(self):
        return any(p.text.strip() for p in self.pages)
