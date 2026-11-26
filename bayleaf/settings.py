"""Development settings for the Bayleaf Canteen POS.

Menu items, users and completed transactions are stored in MySQL (see
pos/models.py, pos/store.py and canteen_pos_database.sql). The cashier's
unpaid working order and the signed-in role still live only in Django's
local-memory session cache (SESSION_ENGINE below) — that is UI state, not a
database record, and keeping it out of MySQL avoids an unnecessary table.

Connection settings are read from environment variables (defaults match a
MySQL Workbench install on the same machine: host 127.0.0.1, port 3306,
database `canteen_pos`, user `root`). See docs/mysql-integration.md to set
DB_PASSWORD (and the others, if different) before running the server.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# The existing HTML/CSS/JS frontend sits in the project root and is served by pos/views.py.
FRONTEND_DIR = BASE_DIR

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-before-deployment")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",")

INSTALLED_APPS = ["pos"]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "bayleaf.urls"
WSGI_APPLICATION = "bayleaf.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": os.environ.get("DB_NAME", "canteen_pos"),
        "USER": os.environ.get("DB_USER", "root"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("DB_PORT", "3306"),
        "OPTIONS": {
            "charset": "utf8mb4",
            # Make MySQL reject the out-of-range/invalid values the CHECK constraints in
            # pos/models.py rely on (MySQL otherwise silently truncates/coerces by default).
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        "CONN_MAX_AGE": 60,
    }
}

# Sessions (login role + the cashier's unpaid order) are kept in process memory.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "bayleaf-sessions",
        "OPTIONS": {"MAX_ENTRIES": 10000},
    }
}
SESSION_ENGINE = "django.contrib.sessions.backends.cache"
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

TIME_ZONE = "Asia/Manila"
USE_TZ = True
USE_I18N = False
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
