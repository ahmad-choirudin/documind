from django.db import migrations


def enable_pgvector(apps, schema_editor):
    """Enable the pgvector extension on PostgreSQL; no-op on other backends."""
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("CREATE EXTENSION IF NOT EXISTS vector")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [migrations.RunPython(enable_pgvector, migrations.RunPython.noop)]
