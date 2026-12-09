"""Django settings for the Team Project Planner API."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY", "django-insecure-local-development-only-key"
)

DEBUG = os.environ.get("DJANGO_DEBUG", "1").lower() in {"1", "true", "yes", "on"}

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")
    if host.strip()
]

INSTALLED_APPS = ["api.apps.ApiConfig"]

MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]

ROOT_URLCONF = "planner.urls"

TEMPLATES: list[dict] = []

WSGI_APPLICATION = "planner.wsgi.application"
ASGI_APPLICATION = "planner.asgi.application"

# The planner deliberately persists to JSON files under ``db/``.  Django's
# built-in database is kept in memory so the project needs no migrations and
# creates no extra files.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

APPEND_SLASH = False
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Overridable so tests (or a deployment) can point at another folder.
PLANNER_DB_DIR = os.environ.get("PLANNER_DB_DIR", str(BASE_DIR / "db"))
PLANNER_OUT_DIR = os.environ.get("PLANNER_OUT_DIR", str(BASE_DIR / "out"))
