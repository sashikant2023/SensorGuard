"""Pytest configuration and shared fixtures for SensorGuard."""

from __future__ import annotations

import os

# Default to SQLite for isolated pytest runs unless DB_HOST/USE_SQLITE is explicitly overridden
os.environ.setdefault("USE_SQLITE", "True")
# Required by Django 5 when Playwright runs live_server in an async event loop thread
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")
