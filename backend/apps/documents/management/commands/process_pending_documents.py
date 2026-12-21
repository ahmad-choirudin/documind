from django.core.management.base import BaseCommand

from apps.documents.models import Document
from apps.documents.processing import enqueue_processing


class Command(BaseCommand):
    help = "Queue text extraction for documents still in 'uploaded' status (e.g. uploaded before Phase 3)."

    def handle(self, *args, **options):
        ids = list(Document.objects.filter(status=Document.Status.UPLOADED).values_list("pk", flat=True))
        for pk in ids:
            enqueue_processing(pk)
        self.stdout.write(self.style.SUCCESS(f"Queued {len(ids)} document(s)."))
