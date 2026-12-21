from django.db import transaction
from django.db.models import Count
from django.http import FileResponse
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from functools import partial

from .models import Document
from .processing import enqueue_processing, reset_for_reprocess
from .serializers import DocumentChunkSerializer, DocumentSerializer, DocumentUploadSerializer
from .throttles import UploadRateThrottle

CONTENT_TYPES = {
    "pdf": "application/pdf",
    "txt": "text/plain; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class DocumentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Documents are always scoped to the requesting user: other users get 404."""

    serializer_class = DocumentSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    lookup_value_regex = "[0-9a-fA-F-]{36}"

    def get_queryset(self):
        qs = Document.objects.filter(owner=self.request.user).annotate(chunk_count=Count("chunks"))
        params = self.request.query_params
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("file_type"):
            qs = qs.filter(file_type=params["file_type"])
        if params.get("q"):
            qs = qs.filter(title__icontains=params["q"])
        return qs

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.action == "create":
            throttles.append(UploadRateThrottle())
        return throttles

    def create(self, request, *args, **kwargs):
        serializer = DocumentUploadSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        document = serializer.save()
        return Response(DocumentSerializer(document).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        document = self.get_object()
        try:
            handle = document.file.open("rb")
        except FileNotFoundError:
            raise NotFound("The stored file is missing.")
        response = FileResponse(
            handle,
            as_attachment=True,
            filename=document.original_filename,
            content_type=CONTENT_TYPES[document.file_type],
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response

    @action(detail=True, methods=["post"])
    def reprocess(self, request, pk=None):
        """Re-run text extraction (e.g. after a failure)."""
        document = self.get_object()
        if not reset_for_reprocess(document):
            return Response({"detail": "The document is currently being processed."}, status=status.HTTP_409_CONFLICT)
        transaction.on_commit(partial(enqueue_processing, document.pk))
        return Response(DocumentSerializer(document).data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["get"])
    def chunks(self, request, pk=None):
        """Extracted passages of this document (optionally `?page_number=3`)."""
        document = self.get_object()
        qs = document.chunks.all()
        page_number = request.query_params.get("page_number")
        if page_number:
            try:
                qs = qs.filter(page_number=int(page_number))
            except ValueError:
                raise ValidationError({"page_number": "Must be an integer."})
        page = self.paginate_queryset(qs)
        serializer = DocumentChunkSerializer(page, many=True)
        return self.get_paginated_response(serializer.data)
