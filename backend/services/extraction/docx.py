"""DOCX text extraction using only the standard library.

DOCX files are zip archives; the text lives in word/document.xml. Word documents
have no fixed pages, so every chunk from a DOCX has page_number = None.
"""
import io
import xml.etree.ElementTree as ET
import zipfile

from .base import ExtractionError, ExtractionResult, PageText

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
P, T, TAB, BR, CR = W + "p", W + "t", W + "tab", W + "br", W + "cr"
MAX_XML_BYTES = 100 * 1024 * 1024


def extract_docx(fileobj):
    try:
        with zipfile.ZipFile(fileobj) as zf:
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_XML_BYTES:
                raise ExtractionError("The document is too large to process.")
            data = zf.read(info)
    except ExtractionError:
        raise
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ExtractionError("The DOCX file is corrupted or unreadable.") from exc

    # Refuse DTDs/entities outright (XML entity-expansion attacks).
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ExtractionError("The DOCX file contains disallowed XML content.")

    paragraphs, stack = [], []
    try:
        for event, el in ET.iterparse(io.BytesIO(data), events=("start", "end")):
            tag = el.tag
            if event == "start":
                if tag == P:
                    stack.append([])
                continue
            if tag == T and stack:
                stack[-1].append(el.text or "")
            elif tag == TAB and stack:
                stack[-1].append("\t")
            elif tag in (BR, CR) and stack:
                stack[-1].append("\n")
            elif tag == P and stack:
                text = "".join(stack.pop()).strip()
                if text:
                    paragraphs.append(text)
            el.clear()
    except ET.ParseError as exc:
        raise ExtractionError("The DOCX file is corrupted or unreadable.") from exc

    return ExtractionResult(pages=[PageText(None, "\n\n".join(paragraphs))], page_count=None)
