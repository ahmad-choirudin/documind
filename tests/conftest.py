import os

# Tests run on SQLite so they work without a database server.
os.environ.setdefault("DB_ENGINE", "sqlite")
os.environ.setdefault("DJANGO_DEBUG", "True")
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "True")
