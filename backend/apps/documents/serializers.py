import hashlib
import os
from functools import partial

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils.text import get_valid_filename
from rest_framework import serializers
from rest_framework.exceptions import APIException

from services.scanning import MalwareDetected, ScannerUnavailable, scan_upload

from .models import Document, DocumentChunk
from .processing import enqueue_processing
from .validators import UploadValidationError, validate_upload


class DuplicateDocument(APIException):
    status_code = 409
    default_detail = "You have already uploaded this file."
    default_code = "duplicate_document"


class ScannerDown(APIException):
    status_code = 503
    default_detail = "Malware scanner unavailable. Please try again later."
    default_code = "scanner_unavailable"


class DocumentSerializer(serializers.ModelSerializer):
    """Public representation. Storage paths and hashes are never exposed."""

    chunk_count = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = (
            "id", "title", "original_filename", "file_type", "size_bytes",
            "status", "error_message", "page_count", "chunk_count",
            "processed_at", "created_at", "updated_at",
        )
        read_only_fields = tuple(f for f in fields if f != "title")

    def get_chunk_count(self, obj):
        return getattr(obj, "chunk_count", 0)


class DocumentChunkSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentChunk
        fields = ("chunk_index", "page_number", "content", "char_count")


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    title = serializers.CharField(required=False, allow_blank=True, max_length=255)

    def validate_file(self, upload):
        try:
            self._file_type = validate_upload(upload, settings.MAX_UPLOAD_MB)
        except UploadValidationError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        try:
            scan_upload(upload)
        except MalwareDetected:
            raise serializers.ValidationError("The file was rejected by the malware scan.")
        except ScannerUnavailable:
            raise ScannerDown()
        return upload

    def create(self, validated_data):
        upload = validated_data["file"]
        user = self.context["request"].user

        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        sha256 = digest.hexdigest()
        upload.seek(0)

        if Document.objects.filter(owner=user, sha256=sha256).exists():
            raise DuplicateDocument()

        filename = get_valid_filename(os.path.basename(upload.name))[:255] or "document"
        title = (validated_data.get("title") or "").strip() or os.path.splitext(filename)[0][:255] or filename

        doc = Document(
            owner=user,
            title=title,
            original_filename=filename,
            file=upload,
            file_type=self._file_type,
            size_bytes=upload.size,
            sha256=sha256,
            status=Document.Status.UPLOADED,
        )
        try:
            with transaction.atomic():
                doc.save()
        except IntegrityError:
            if doc.file:
                doc.file.delete(save=False)
            raise DuplicateDocument()
        # Queue text extraction once the row is committed (never before).
        transaction.on_commit(partial(enqueue_processing, doc.pk))
        return doc
