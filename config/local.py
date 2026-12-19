"""Development only. Persist local sessions, never send external mail."""
import secrets

from .settings import *

DEBUG = True
ALLOWED_HOSTS = ['localhost', '127.0.0.1', '[::1]']
_key_path = BASE_DIR / '.local-key'
try:
    _key_path.touch(mode=0o600, exist_ok=False)
except FileExistsError:
    SECRET_KEY = _key_path.read_text(encoding='ascii').strip()
else:
    SECRET_KEY = secrets.token_urlsafe(64)
    _key_path.write_text(SECRET_KEY, encoding='ascii')
MAILERS = {'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
