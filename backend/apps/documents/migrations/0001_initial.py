import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import apps.documents.models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Document",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=255)),
                ("original_filename", models.CharField(max_length=255)),
                ("file", models.FileField(max_length=500, upload_to=apps.documents.models.document_upload_path)),
                ("file_type", models.CharField(choices=[("pdf", "PDF"), ("txt", "Text"), ("docx", "Word")], max_length=10)),
                ("size_bytes", models.BigIntegerField()),
                ("sha256", models.CharField(max_length=64)),
                ("status", models.CharField(
                    choices=[("uploaded", "Uploaded"), ("processing", "Processing"), ("ready", "Ready"), ("failed", "Failed")],
                    default="uploaded", max_length=20)),
                ("error_message", models.TextField(blank=True, default="")),
                ("page_count", models.PositiveIntegerField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="documents", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="document",
            index=models.Index(fields=["owner", "status"], name="documents_d_owner_i_5f1c2a_idx"),
        ),
        migrations.AddConstraint(
            model_name="document",
            constraint=models.UniqueConstraint(fields=("owner", "sha256"), name="unique_document_per_owner"),
        ),
    ]
