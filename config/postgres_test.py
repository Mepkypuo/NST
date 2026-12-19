"""PostgreSQL CI using a disposable database."""
import os
from .local import *

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "nst",
        "USER": "nst",
        "PASSWORD": os.environ["NST_TEST_DB_PASSWORD"],
        "HOST": "127.0.0.1",
        "PORT": "5432",
    }
}
