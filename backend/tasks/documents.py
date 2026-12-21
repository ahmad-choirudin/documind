import io
import logging

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.documents.models import Document, DocumentChunk
from apps.documents.processing import stale_cutoff
from services.chunking import chunk_pages
from services.extraction import ExtractionError, extract_text

logger = logging.getLogger(__name__)


def _fail(document_id, message):
    Document.objects.filter(pk=document_id).update(
        status=Document.Status.FAILED,
        error_message=message[:500],
        updated_at=timezone.now(),
    )


@shared_task(name="documents.process_document")
def process_document(document_id):
    """Extract text, split into chunks and store them. Safe to run more than once."""
    claimable = Q(status__in=[Document.Status.UPLOADED, Document.Status.FAILED]) | Q(
        status=Document.Status.PROCESSING, updated_at__lt=stale_cutoff()
    )
    claimed = (
        Document.objects.filter(claimable, pk=document_id)
        .update(status=Document.Status.PROCESSING, error_message="", updated_at=timezone.now())
    )
    if not claimed:
        return "skipped"

    document = Document.objects.get(pk=document_id)
    try:
        with document.file.open("rb") as handle:
            data = io.BytesIO(handle.read())
        result = extract_text(data, document.file_type, max_chars=settings.MAX_EXTRACT_CHARS)
        pieces = chunk_pages(result.pages, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP)
        if not pieces:
            raise ExtractionError("The document contains no text.")

        now = timezone.now()
        with transaction.atomic():
            DocumentChunk.objects.filter(document_id=document.pk).delete()
            DocumentChunk.objects.bulk_create(
                [
                    DocumentChunk(
                        document_id=document.pk,
                        chunk_index=i,
                        page_number=piece.page_number,
                        content=piece.text,
                        char_count=len(piece.text),
                    )
                    for i, piece in enumerate(pieces)
                ],
                batch_size=500,
            )
            Document.objects.filter(pk=document.pk).update(
                status=Document.Status.READY,
                page_count=result.page_count,
                processed_at=now,
                error_message="",
                updated_at=now,
            )
        return "ready"
    except ExtractionError as exc:
        _fail(document.pk, str(exc))
        return "failed"
    except Exception:
        logger.exception("Unexpected error while processing document %s", document_id)
        _fail(document.pk, "Unexpected error while processing the document.")
        return "failed"
