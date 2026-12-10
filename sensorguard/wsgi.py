"""WSGI config for SensorGuard."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sensorguard.settings")

application = get_wsgi_application()
