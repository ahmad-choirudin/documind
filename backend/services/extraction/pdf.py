"""PDF text extraction with pypdf (pure Python). Scanned PDFs need OCR (not supported)."""
import logging

from .base import ExtractionError, ExtractionResult, PageText

logger = logging.getLogger(__name__)


def extract_pdf(fileobj):
    from pypdf import PdfReader

    try:
        reader = PdfReader(fileobj)
        if reader.is_encrypted:
            if not reader.decrypt(""):
                raise ExtractionError("The PDF is password-protected.")
        page_objects = list(reader.pages)
    except ExtractionError:
        raise
    except Exception as exc:
        logger.info("PDF could not be opened: %s", exc.__class__.__name__)
        raise ExtractionError("The PDF is corrupted, encrypted or unreadable.") from exc

    pages = []
    for number, page in enumerate(page_objects, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:  # a single bad page should not fail the document
            logger.info("PDF page %s unreadable: %s", number, exc.__class__.__name__)
            text = ""
        pages.append(PageText(number, text))
    return ExtractionResult(pages=pages, page_count=len(pages))
