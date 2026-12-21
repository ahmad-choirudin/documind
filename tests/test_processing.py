from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.documents.models import Document
from tasks.documents import process_document

from .pdf_helpers import make_docx_text, make_pdf

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"

LONG_TEXT = "\n\n".join(f"Paragraph {i}. " + "lorem ipsum dolor sit amet " * 12 for i in range(40))


def upload(client, name, data):
    res = client.post("/api/documents/", {"file": SimpleUploadedFile(name, data)}, format="multipart")
    assert res.status_code == 201, res.content
    return res.json()["id"]


@pytest.fixture(autouse=True)
def _isolate(settings, tmp_path):
    cache.clear()
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.CLAMAV_HOST = ""


@pytest.fixture
def user(db):
    return User.objects.create_user(email="ana@example.com", password=PASSWORD)


@pytest.fixture
def other(db):
    return User.objects.create_user(email="budi@example.com", password=PASSWORD)


@pytest.fixture
def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def queued(monkeypatch):
    """Replace Celery dispatch with a recorder."""
    calls = []
    monkeypatch.setattr("apps.documents.processing.dispatch", lambda document_id: calls.append(str(document_id)))
    return calls


# ---- task ---------------------------------------------------------------------
def test_process_txt(client):
    doc_id = upload(client, "long.txt", LONG_TEXT.encode())
    assert client.get(f"/api/documents/{doc_id}/").json()["status"] == "uploaded"

    assert process_document(doc_id) == "ready"

    body = client.get(f"/api/documents/{doc_id}/").json()
    assert body["status"] == "ready"
    assert body["chunk_count"] > 3
    assert body["processed_at"] is not None
    chunks = Document.objects.get(pk=doc_id).chunks.all()
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert all(c.page_number is None and len(c.content) <= 1000 for c in chunks)


def test_process_pdf_keeps_page_numbers(client):
    doc_id = upload(client, "two.pdf", make_pdf(["Apples are red", "Bananas are yellow"]))
    assert process_document(doc_id) == "ready"

    doc = Document.objects.get(pk=doc_id)
    assert doc.page_count == 2
    by_page = {c.page_number: c.content for c in doc.chunks.all()}
    assert set(by_page) == {1, 2}
    assert "Bananas" in by_page[2]


def test_process_docx(client):
    doc_id = upload(client, "w.docx", make_docx_text(["Hello from Word", "Second paragraph"]))
    assert process_document(doc_id) == "ready"
    chunk = Document.objects.get(pk=doc_id).chunks.get()
    assert "Hello from Word" in chunk.content and chunk.page_number is None


def test_empty_docx_marks_failed_with_message(client):
    doc_id = upload(client, "empty.docx", make_docx_text([]))
    assert process_document(doc_id) == "failed"
    body = client.get(f"/api/documents/{doc_id}/").json()
    assert body["status"] == "failed"
    assert "no text" in body["error_message"].lower()
    assert body["chunk_count"] == 0


def test_task_is_idempotent(client):
    doc_id = upload(client, "long.txt", LONG_TEXT.encode())
    assert process_document(doc_id) == "ready"
    count = Document.objects.get(pk=doc_id).chunks.count()
    assert process_document(doc_id) == "skipped"
    assert Document.objects.get(pk=doc_id).chunks.count() == count


def test_missing_document_is_skipped(db):
    assert process_document("00000000-0000-0000-0000-000000000000") == "skipped"


def test_stale_processing_is_reclaimed(client):
    doc_id = upload(client, "a.txt", b"some real text here")
    Document.objects.filter(pk=doc_id).update(
        status="processing", updated_at=timezone.now() - timedelta(hours=1)
    )
    assert process_document(doc_id) == "ready"


def test_recent_processing_is_not_reclaimed(client):
    doc_id = upload(client, "a.txt", b"some real text here")
    Document.objects.filter(pk=doc_id).update(status="processing", updated_at=timezone.now())
    assert process_document(doc_id) == "skipped"


# ---- queueing -----------------------------------------------------------------
def test_upload_queues_processing_after_commit(client, queued, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        doc_id = upload(client, "a.txt", b"hello there")
    assert queued == [doc_id]


def test_queue_failure_marks_document_failed(client, monkeypatch, django_capture_on_commit_callbacks):
    def boom(document_id):
        raise ConnectionError("redis down")

    monkeypatch.setattr("apps.documents.processing.dispatch", boom)
    with django_capture_on_commit_callbacks(execute=True):
        doc_id = upload(client, "a.txt", b"hello there")
    body = client.get(f"/api/documents/{doc_id}/").json()
    assert body["status"] == "failed"
    assert "queue" in body["error_message"].lower()


def test_reprocess_failed_document(client, queued, django_capture_on_commit_callbacks):
    doc_id = upload(client, "a.txt", b"hello there")
    Document.objects.filter(pk=doc_id).update(status="failed", error_message="boom")
    with django_capture_on_commit_callbacks(execute=True):
        res = client.post(f"/api/documents/{doc_id}/reprocess/")
    assert res.status_code == 202
    assert res.json()["status"] == "uploaded" and res.json()["error_message"] == ""
    assert queued == [doc_id]


def test_reprocess_refused_while_processing(client, queued):
    doc_id = upload(client, "a.txt", b"hello there")
    Document.objects.filter(pk=doc_id).update(status="processing", updated_at=timezone.now())
    assert client.post(f"/api/documents/{doc_id}/reprocess/").status_code == 409


def test_reprocess_ready_replaces_chunks(client):
    doc_id = upload(client, "long.txt", LONG_TEXT.encode())
    process_document(doc_id)
    before = Document.objects.get(pk=doc_id).chunks.count()
    assert client.post(f"/api/documents/{doc_id}/reprocess/").status_code == 202
    assert process_document(doc_id) == "ready"
    assert Document.objects.get(pk=doc_id).chunks.count() == before


# ---- chunks endpoint & access control --------------------------------------------
def test_chunks_endpoint_and_page_filter(client):
    doc_id = upload(client, "two.pdf", make_pdf(["Apples are red", "Bananas are yellow"]))
    process_document(doc_id)
    res = client.get(f"/api/documents/{doc_id}/chunks/")
    assert res.status_code == 200 and res.json()["count"] == 2
    page2 = client.get(f"/api/documents/{doc_id}/chunks/?page_number=2").json()["results"]
    assert len(page2) == 1 and "Bananas" in page2[0]["content"]
    assert set(page2[0]) == {"chunk_index", "page_number", "content", "char_count"}
    assert client.get(f"/api/documents/{doc_id}/chunks/?page_number=x").status_code == 400


def test_other_user_cannot_read_chunks_or_reprocess(client, other):
    doc_id = upload(client, "long.txt", LONG_TEXT.encode())
    process_document(doc_id)
    c2 = APIClient()
    c2.force_authenticate(other)
    assert c2.get(f"/api/documents/{doc_id}/chunks/").status_code == 404
    assert c2.post(f"/api/documents/{doc_id}/reprocess/").status_code == 404


def test_deleting_document_deletes_chunks(client):
    from apps.documents.models import DocumentChunk

    doc_id = upload(client, "long.txt", LONG_TEXT.encode())
    process_document(doc_id)
    assert DocumentChunk.objects.count() > 0
    assert client.delete(f"/api/documents/{doc_id}/").status_code == 204
    assert DocumentChunk.objects.count() == 0
