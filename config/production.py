"""Deployment over HTTPS. Read credentials from the process environment."""
import os
from django.core.exceptions import ImproperlyConfigured
from .settings import *


def required(name):
    value = os.environ.get(name, '').strip()
    if not value:
        raise ImproperlyConfigured(f'Missing {name}')
    return value


DEBUG = False
SECRET_KEY = required('NST_SECRET_KEY')
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith('django-insecure-'):
    raise ImproperlyConfigured('Generate a new NST_SECRET_KEY')
ALLOWED_HOSTS = [h.strip() for h in required('NST_ALLOWED_HOSTS').split(',') if h.strip()]
if not ALLOWED_HOSTS or any('*' in h for h in ALLOWED_HOSTS):
    raise ImproperlyConfigured('Specify explicit NST_ALLOWED_HOSTS')
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 3600
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
DEFAULT_FROM_EMAIL = required('NST_FROM_EMAIL')
MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'OPTIONS': {
            'host': required('NST_SMTP_HOST'),
            'username': required('NST_SMTP_USER'),
            'password': required('NST_SMTP_PASSWORD'),
            'use_ssl': True,
            'port': 465,
            'timeout': 10,
        },
    },
}

if os.environ.get("NST_DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": required("NST_DB_NAME"),
            "USER": required("NST_DB_USER"),
            "PASSWORD": required("NST_DB_PASSWORD"),
            "HOST": required("NST_DB_HOST"),
            "PORT": os.environ.get("NST_DB_PORT", "5432"),
            "OPTIONS": {"sslmode": os.environ.get("NST_DB_SSLMODE", "verify-full")},
        }
    }
