import io
import zipfile

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.documents.models import Document
from services.scanning import MalwareDetected, ScannerUnavailable

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def make_docx(extra=b"hello"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w:document/>")
        zf.writestr("note.txt", extra)
    return buf.getvalue()


def upload(client, name, data, **extra):
    return client.post(
        "/api/documents/",
        {"file": SimpleUploadedFile(name, data), **extra},
        format="multipart",
    )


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


# ---- upload: success -------------------------------------------------------
@pytest.mark.parametrize(
    "name,data,file_type",
    [
        ("notes.txt", b"hello world\n", "txt"),
        ("paper.pdf", PDF_BYTES, "pdf"),
        ("report.docx", make_docx(), "docx"),
    ],
)
def test_upload_valid_files(client, name, data, file_type):
    res = upload(client, name, data)
    assert res.status_code == 201, res.content
    body = res.json()
    assert body["file_type"] == file_type
    assert body["status"] == "uploaded"
    assert body["size_bytes"] == len(data)
    assert body["title"] == name.rsplit(".", 1)[0]
    # internal fields must never leak
    for secret in ("file", "sha256", "owner"):
        assert secret not in body


def test_upload_custom_title(client):
    res = upload(client, "a.txt", b"abc", title="My Title")
    assert res.json()["title"] == "My Title"


def test_stored_name_is_not_user_controlled(client):
    res = upload(client, "../../evil name.txt", b"abc")
    assert res.status_code == 201
    doc = Document.objects.get(pk=res.json()["id"])
    assert ".." not in doc.file.name
    assert doc.file.name == f"documents/{doc.owner_id}/{doc.id}.txt"


# ---- upload: rejection -----------------------------------------------------
def test_reject_unsupported_extension(client):
    assert upload(client, "run.exe", b"MZ....").status_code == 400


def test_reject_pdf_with_wrong_content(client):
    assert upload(client, "fake.pdf", b"just text").status_code == 400


def test_reject_docx_that_is_not_word(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.txt", "x")
    assert upload(client, "fake.docx", buf.getvalue()).status_code == 400
    assert upload(client, "fake2.docx", b"not a zip").status_code == 400


def test_reject_binary_txt(client):
    assert upload(client, "bin.txt", b"abc\x00\x01\x02").status_code == 400


def test_reject_empty_file(client):
    assert upload(client, "empty.txt", b"").status_code == 400


def test_reject_oversize(client, settings):
    settings.MAX_UPLOAD_MB = 1
    res = upload(client, "big.txt", b"a" * (1024 * 1024 + 1))
    assert res.status_code == 400


def test_duplicate_upload_conflict(client):
    assert upload(client, "a.txt", b"same content").status_code == 201
    assert upload(client, "b.txt", b"same content").status_code == 409


def test_same_file_allowed_for_different_users(client, other):
    assert upload(client, "a.txt", b"same content").status_code == 201
    c2 = APIClient()
    c2.force_authenticate(other)
    assert upload(c2, "a.txt", b"same content").status_code == 201


def test_upload_requires_auth(db):
    assert upload(APIClient(), "a.txt", b"abc").status_code == 401


# ---- malware scan ----------------------------------------------------------
def test_infected_file_rejected(client, settings, monkeypatch):
    def fake_scan(_upload):
        raise MalwareDetected("stream: Eicar-Test-Signature FOUND")

    monkeypatch.setattr("apps.documents.serializers.scan_upload", fake_scan)
    res = upload(client, "a.txt", b"abc")
    assert res.status_code == 400
    assert Document.objects.count() == 0


def test_scanner_down_fails_closed(client, monkeypatch):
    def fake_scan(_upload):
        raise ScannerUnavailable("connection refused")

    monkeypatch.setattr("apps.documents.serializers.scan_upload", fake_scan)
    assert upload(client, "a.txt", b"abc").status_code == 503


# ---- access control --------------------------------------------------------
def test_list_only_returns_own_documents(client, other):
    upload(client, "mine.txt", b"mine")
    c2 = APIClient()
    c2.force_authenticate(other)
    upload(c2, "theirs.txt", b"theirs")

    res = client.get("/api/documents/")
    assert res.status_code == 200
    titles = [d["title"] for d in res.json()["results"]]
    assert titles == ["mine"]


def test_other_users_document_is_404(client, other):
    c2 = APIClient()
    c2.force_authenticate(other)
    doc_id = upload(c2, "theirs.txt", b"theirs").json()["id"]

    assert client.get(f"/api/documents/{doc_id}/").status_code == 404
    assert client.get(f"/api/documents/{doc_id}/download/").status_code == 404
    assert client.patch(f"/api/documents/{doc_id}/", {"title": "x"}, format="json").status_code == 404
    assert client.delete(f"/api/documents/{doc_id}/").status_code == 404
    assert Document.objects.filter(pk=doc_id).exists()


def test_documents_require_auth(db):
    c = APIClient()
    assert c.get("/api/documents/").status_code == 401


# ---- download / update / delete ---------------------------------------------
def test_download_own_file(client):
    data = b"download me"
    doc_id = upload(client, "dl.txt", data).json()["id"]
    res = client.get(f"/api/documents/{doc_id}/download/")
    assert res.status_code == 200
    assert b"".join(res.streaming_content) == data
    assert "attachment" in res["Content-Disposition"]
    assert res["X-Content-Type-Options"] == "nosniff"


def test_rename_but_not_change_status(client):
    doc_id = upload(client, "a.txt", b"abc").json()["id"]
    res = client.patch(f"/api/documents/{doc_id}/", {"title": "New", "status": "ready"}, format="json")
    assert res.status_code == 200
    assert res.json()["title"] == "New"
    assert res.json()["status"] == "uploaded"


def test_delete_removes_stored_file(client):
    doc_id = upload(client, "a.txt", b"abc").json()["id"]
    doc = Document.objects.get(pk=doc_id)
    storage, name = doc.file.storage, doc.file.name
    assert storage.exists(name)
    assert client.delete(f"/api/documents/{doc_id}/").status_code == 204
    assert not storage.exists(name)


def test_filter_by_status_and_search(client):
    upload(client, "alpha.txt", b"aaa")
    upload(client, "beta.txt", b"bbb")
    res = client.get("/api/documents/?q=alp")
    assert [d["title"] for d in res.json()["results"]] == ["alpha"]
    assert client.get("/api/documents/?status=ready").json()["count"] == 0
