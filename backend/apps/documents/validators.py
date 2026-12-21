"""Upload validation. Deliberately free of Django imports so it is easy to test.

Never trust the client's filename or Content-Type: we check the extension AND the
real file content (magic bytes / structure) and the size.
"""
import os
import zipfile

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".txt": "txt", ".docx": "docx"}
MAX_ZIP_ENTRIES = 10_000
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024  # zip-bomb guard for DOCX
TEXT_SAMPLE_BYTES = 8192


class UploadValidationError(Exception):
    """Raised with a user-safe message when an upload is rejected."""


def validate_upload(upload, max_mb):
    """Validate an uploaded file and return its file type ('pdf'|'txt'|'docx')."""
    name = os.path.basename(upload.name or "")
    file_type = ALLOWED_EXTENSIONS.get(os.path.splitext(name)[1].lower())
    if not file_type:
        raise UploadValidationError("Unsupported file type. Allowed: PDF, TXT, DOCX.")

    if upload.size == 0:
        raise UploadValidationError("The file is empty.")
    if upload.size > max_mb * 1024 * 1024:
        raise UploadValidationError(f"The file is too large (maximum {max_mb} MB).")

    upload.seek(0)
    try:
        _CHECKS[file_type](upload)
    finally:
        upload.seek(0)
    return file_type


def _check_pdf(f):
    if b"%PDF-" not in f.read(1024):
        raise UploadValidationError("The file content is not a valid PDF.")


def _check_txt(f):
    sample = f.read(TEXT_SAMPLE_BYTES)
    if b"\x00" in sample:
        raise UploadValidationError("The file is not a plain text file.")
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        # A multi-byte character cut off at the end of the sample is fine.
        truncated_tail = len(sample) == TEXT_SAMPLE_BYTES and exc.reason == "unexpected end of data"
        if not truncated_tail:
            raise UploadValidationError("Text files must be UTF-8 encoded.") from exc


def _check_docx(f):
    try:
        with zipfile.ZipFile(f) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
                raise UploadValidationError("The DOCX file is too large or complex.")
            names = set(zf.namelist())
    except zipfile.BadZipFile as exc:
        raise UploadValidationError("The file content is not a valid DOCX.") from exc
    if not {"[Content_Types].xml", "word/document.xml"} <= names:
        raise UploadValidationError("The file content is not a valid DOCX.")


_CHECKS = {"pdf": _check_pdf, "txt": _check_txt, "docx": _check_docx}
