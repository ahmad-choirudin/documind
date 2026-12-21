"""Queueing helpers for document processing."""
import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import Document

logger = logging.getLogger(__name__)


def stale_cutoff():
    return timezone.now() - timedelta(minutes=settings.PROCESSING_TIMEOUT_MINUTES)


def dispatch(document_id):
    """Send the processing task to Celery (separate function so tests can replace it)."""
    from tasks.documents import process_document

    process_document.delay(str(document_id))


def enqueue_processing(document_id):
    """Queue processing. Never raises: if the broker is down the document is marked failed."""
    try:
        dispatch(document_id)
    except Exception:
        logger.exception("Could not queue document %s for processing", document_id)
        Document.objects.filter(pk=document_id, status=Document.Status.UPLOADED).update(
            status=Document.Status.FAILED,
            error_message="Could not queue the document for processing. Please retry.",
            updated_at=timezone.now(),
        )


def reset_for_reprocess(document):
    """Put a document back to 'uploaded'. Returns False if it is actively being processed."""
    busy = Q(status=Document.Status.PROCESSING, updated_at__gte=stale_cutoff())
    updated = (
        Document.objects.filter(pk=document.pk)
        .exclude(busy)
        .update(status=Document.Status.UPLOADED, error_message="", updated_at=timezone.now())
    )
    if updated:
        document.status = Document.Status.UPLOADED
        document.error_message = ""
    return bool(updated)
