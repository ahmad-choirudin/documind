# DocuMind

AI-powered document intelligence and knowledge management platform.
Stack: Django, DRF, PostgreSQL + pgvector, Celery + Redis, AI model API, object storage.

## Phase roadmap

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Foundation + authentication | ✅ done |
| 2 | Document upload, validation, storage | ✅ this zip |
| 3 | Text extraction + chunking (Celery) | ✅ this zip |
| 4 | Embeddings + semantic search | next |
| 5 | Collections + tags | |
| 6 | Summarization + grounded Q&A with citations | |
| 7 | Frontend workspace | |
| 8 | Analytics + hardening | |

## Quick start (Phase 1)

```bash
cp .env.example .env            # then edit secrets
docker compose up -d            # PostgreSQL (pgvector) + Redis

cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Celery worker (used from Phase 3):

```bash
cd backend && celery -A config worker -l info
```

## Run tests

Tests use SQLite, so no database server is needed:

```bash
pip install -r backend/requirements.txt
pytest            # run from the project root
```

## API (Phase 1)

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| GET | `/api/health/` | no | Health check |
| POST | `/api/auth/register/` | no | `{email, password, first_name?, last_name?}` |
| POST | `/api/auth/login/` | no | Returns `access` + `refresh` JWT |
| POST | `/api/auth/refresh/` | no | `{refresh}` → new tokens |
| GET/PATCH | `/api/auth/me/` | Bearer | Current user |
| POST | `/api/auth/change-password/` | Bearer | `{old_password, new_password}` |

Use `Authorization: Bearer <access>` on protected endpoints.

## Security notes

- Secrets only via environment variables; `.env` is git-ignored.
- `DJANGO_SECRET_KEY` is mandatory when `DJANGO_DEBUG=False`.
- Passwords validated (min 10 chars, common-password check); login/register throttled.
- Production mode enables secure cookies, HTTPS redirect and HSTS.
- pgvector is enabled by migration `accounts/0002` on PostgreSQL.

## Phase 2: documents

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/documents/` | Upload (`multipart/form-data`: `file`, optional `title`) |
| GET | `/api/documents/` | List own documents (`?status=`, `?file_type=`, `?q=`), paginated |
| GET | `/api/documents/<id>/` | Detail incl. processing `status` |
| PATCH | `/api/documents/<id>/` | Rename (`title` only) |
| GET | `/api/documents/<id>/download/` | Download original file |
| DELETE | `/api/documents/<id>/` | Delete document and stored file |

Upload checks: extension (PDF/TXT/DOCX), real content (magic bytes / DOCX structure), size
(`MAX_UPLOAD_MB`), empty files, duplicates per user (409), upload rate limit (30/hour).
Files are stored under an unguessable path and are only reachable through the API;
other users always get `404`.

```bash
curl -X POST localhost:8000/api/auth/register/ -H "Content-Type: application/json" \
  -d '{"email":"me@example.com","password":"Str0ng-Passw0rd!"}'
TOKEN=$(curl -s -X POST localhost:8000/api/auth/login/ -H "Content-Type: application/json" \
  -d '{"email":"me@example.com","password":"Str0ng-Passw0rd!"}' | python -c "import sys,json;print(json.load(sys.stdin)['access'])")
curl -X POST localhost:8000/api/documents/ -H "Authorization: Bearer $TOKEN" -F "file=@README.md;filename=notes.txt"
curl localhost:8000/api/documents/ -H "Authorization: Bearer $TOKEN"
```

### Object storage (optional)

Default is local disk (`media/`). For S3-compatible storage with MinIO:

```bash
# in .env: STORAGE_BACKEND=s3 and S3_* values
docker compose --profile s3 up -d      # MinIO (console on :9001) + bucket creation
```

### Malware scan (optional)

```bash
docker compose --profile scan up -d    # ClamAV (first start downloads signatures, ~1-2 min)
# in .env: CLAMAV_HOST=localhost
```

With `SCAN_FAIL_CLOSED=True` uploads are refused (503) while the scanner is unreachable.
Make sure clamd's `StreamMaxLength` is at least `MAX_UPLOAD_MB`.

### Codespaces

New Codespaces are prepared automatically by `.devcontainer/` (secrets generated, services started,
migrations applied). Forwarded-port URLs are added to `ALLOWED_HOSTS`/CORS automatically.

## Phase 3: processing pipeline

Upload → validate → **extract text → split into chunks** → status `ready`.

```bash
# second terminal: the worker that processes uploads
cd backend && source .venv/bin/activate
celery -A config worker -l info
```

No worker handy? Set `CELERY_TASK_ALWAYS_EAGER=True` in `.env`; processing then runs inside the upload request.
Documents uploaded before Phase 3: `python manage.py process_pending_documents`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/documents/<id>/` | Now includes `status`, `error_message`, `page_count`, `chunk_count` |
| GET | `/api/documents/<id>/chunks/` | Extracted passages (`?page_number=3`), paginated |
| POST | `/api/documents/<id>/reprocess/` | Retry/redo extraction (202; 409 if currently processing) |

Status flow: `uploaded → processing → ready | failed` (`error_message` explains failures, e.g. password-protected or scanned PDF).

- **PDF**: per-page extraction with pypdf, so every chunk keeps its page number. Scanned PDFs need OCR (not included).
- **DOCX**: standard-library XML parsing (DTDs rejected). Word has no fixed pages, so `page_number` is `null`.
- **TXT**: UTF-8.
- Chunks: ~`CHUNK_SIZE` characters with `CHUNK_OVERLAP` overlap, cut at paragraph/sentence/word boundaries.
- Safe to retry: tasks claim a document atomically, and a worker crash is recovered after `PROCESSING_TIMEOUT_MINUTES`.
- If Redis is down at upload time, the document is marked `failed` ("Could not queue…") and can be retried via `reprocess`.
