import io
import zipfile

import pytest

from services.extraction import ExtractionError, extract_text

from .pdf_helpers import make_docx_text, make_pdf


def test_txt_utf8_and_crlf():
    result = extract_text(io.BytesIO("Halo dunia\r\nBaris dua é".encode()), "txt")
    assert result.pages[0].number is None
    assert result.pages[0].text == "Halo dunia\nBaris dua é"
    assert result.page_count is None


def test_txt_empty_text_rejected():
    with pytest.raises(ExtractionError):
        extract_text(io.BytesIO(b"   \n  "), "txt")


def test_docx_paragraphs():
    data = make_docx_text(["First paragraph", "Second & third <ok>"])
    result = extract_text(io.BytesIO(data), "docx")
    assert result.pages[0].text == "First paragraph\n\nSecond & third <ok>"


def test_docx_without_text_rejected():
    with pytest.raises(ExtractionError):
        extract_text(io.BytesIO(make_docx_text([])), "docx")


def test_docx_with_doctype_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')
    with pytest.raises(ExtractionError):
        extract_text(io.BytesIO(buf.getvalue()), "docx")


def test_pdf_pages():
    result = extract_text(io.BytesIO(make_pdf(["Apples are red", "Bananas are yellow"])), "pdf")
    assert result.page_count == 2
    assert [p.number for p in result.pages] == [1, 2]
    assert "Apples" in result.pages[0].text
    assert "Bananas" in result.pages[1].text


def test_pdf_garbage_rejected():
    with pytest.raises(ExtractionError):
        extract_text(io.BytesIO(b"%PDF-1.4 this is not really a pdf"), "pdf")


def test_pdf_without_text_rejected():
    with pytest.raises(ExtractionError):
        extract_text(io.BytesIO(make_pdf([""])), "pdf")
