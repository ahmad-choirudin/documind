import uuid

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver


def document_upload_path(instance, filename):
    """Store under an unguessable name; the original filename is kept in the DB only."""
    return f"documents/{instance.owner_id}/{instance.id}.{instance.file_type}"


class Document(models.Model):
    class FileType(models.TextChoices):
        PDF = "pdf", "PDF"
        TXT = "txt", "Text"
        DOCX = "docx", "Word"

    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=255)
    original_filename = models.CharField(max_length=255)
    file = models.FileField(upload_to=document_upload_path, max_length=500)
    file_type = models.CharField(max_length=10, choices=FileType.choices)
    size_bytes = models.BigIntegerField()
    sha256 = models.CharField(max_length=64)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UPLOADED)
    error_message = models.TextField(blank=True, default="")
    page_count = models.PositiveIntegerField(null=True, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "sha256"], name="unique_document_per_owner"),
        ]
        indexes = [
            models.Index(fields=["owner", "status"], name="documents_d_owner_i_5f1c2a_idx"),
        ]

    def __str__(self):
        return self.title


class DocumentChunk(models.Model):
    """A passage of extracted text. Embeddings are attached in Phase 4."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="chunks")
    chunk_index = models.PositiveIntegerField()
    page_number = models.PositiveIntegerField(null=True, blank=True)
    content = models.TextField()
    char_count = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["chunk_index"]
        constraints = [
            models.UniqueConstraint(fields=["document", "chunk_index"], name="unique_chunk_index_per_document"),
        ]

    def __str__(self):
        return f"{self.document_id}#{self.chunk_index}"

@receiver(post_delete, sender=Document)
def delete_stored_file(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)
