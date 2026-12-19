"""Opt-in PostgreSQL for local development. Never fall back to SQLite."""
import os

from django.core.exceptions import ImproperlyConfigured

from .local import *

_password = os.environ.get("NST_DB_PASSWORD")
if not _password:
    raise ImproperlyConfigured("Для локальной PostgreSQL задайте NST_DB_PASSWORD.")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("NST_DB_NAME", "nst_local"),
        "USER": os.environ.get("NST_DB_USER", "nst_local"),
        "PASSWORD": _password,
        "HOST": "127.0.0.1",
        "PORT": os.environ.get("NST_DB_PORT", "55432"),
        "OPTIONS": {"connect_timeout": 5},
    }
}
