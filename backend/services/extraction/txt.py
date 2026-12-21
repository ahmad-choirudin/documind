from .base import ExtractionResult, PageText


def extract_txt(fileobj):
    raw = fileobj.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("utf-8", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    return ExtractionResult(pages=[PageText(None, text)], page_count=None)
