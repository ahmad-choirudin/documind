from .base import ExtractionError, ExtractionResult, PageText

__all__ = ["extract_text", "ExtractionError", "ExtractionResult", "PageText"]

DEFAULT_MAX_CHARS = 20_000_000


def extract_text(fileobj, file_type, max_chars=DEFAULT_MAX_CHARS):
    """Extract text from a file-like object. Raises ExtractionError with a user-safe message."""
    if file_type == "pdf":
        from .pdf import extract_pdf as extractor
    elif file_type == "docx":
        from .docx import extract_docx as extractor
    elif file_type == "txt":
        from .txt import extract_txt as extractor
    else:
        raise ExtractionError("Unsupported file type.")

    result = extractor(fileobj)
    if result.total_chars > max_chars:
        raise ExtractionError("The document is too large to process.")
    if not result.has_text:
        if file_type == "pdf":
            raise ExtractionError("No selectable text found. Scanned documents are not supported yet (no OCR).")
        raise ExtractionError("The document contains no text.")
    return result
