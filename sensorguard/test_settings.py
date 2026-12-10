"""Test settings for pytest-django (uses SQLite by default unless USE_POSTGRES_FOR_TESTS=True)."""

from __future__ import annotations

import os

from sensorguard.settings import *  # noqa: F401, F403

if os.getenv("USE_POSTGRES_FOR_TESTS", "False").lower() not in {"1", "true", "yes"}:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(BASE_DIR / "test_db.sqlite3"),  # noqa: F405
        }
    }
