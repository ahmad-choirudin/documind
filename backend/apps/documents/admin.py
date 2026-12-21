from django.contrib import admin

from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "file_type", "status", "size_bytes", "created_at")
    list_filter = ("status", "file_type")
    search_fields = ("title", "original_filename", "owner__email")
    readonly_fields = [f.name for f in Document._meta.fields if f.name not in ("title", "status", "error_message")]

    def has_add_permission(self, request):
        return False
