"""
Django base settings — shared across environments.
"""

from pathlib import Path

import os

import yaml

BASE_DIR = Path(__file__).resolve().parent.parent.parent

_CONFIG_PATH = BASE_DIR / "config.yml"
with _CONFIG_PATH.open(encoding="utf-8") as _config_file:
    APP_CONFIG = yaml.safe_load(_config_file) or {}

_DJANGO = APP_CONFIG.get("django") or {}
_ORACLE = APP_CONFIG.get("oracle") or {}
_ORACLE_POOL = _ORACLE.get("pool") or {}

SECRET_KEY = _DJANGO["secret_key"]

DEBUG = False

ALLOWED_HOSTS: list[str] = list(_DJANGO.get("allowed_hosts") or [])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "corsheaders",
    "django_filters",
    "rest_framework",
    "rest_framework.authtoken",
    # Local
    "apps.core",
    "apps.users",
    "apps.catalog",
    "apps.outlets",
    "apps.inventory",
    "apps.sales",
    "apps.finance",
    "apps.targets",
    "apps.tdda",
    "apps.compat",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Oracle — Easy Connect in NAME (HOST/PORT empty). FREEPDB1 is a service name, not a SID.
# ORACLE_CONNECTION_STRING env overrides config.yml (used by Docker Compose).
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.oracle",
        "NAME": os.environ.get(
            "ORACLE_CONNECTION_STRING",
            _ORACLE.get("connection_string", "localhost:1521/FREEPDB1"),
        ),
        "USER": _ORACLE.get("user", ""),
        "PASSWORD": _ORACLE.get("password", ""),
        "OPTIONS": {
            "pool": {
                "min": int(_ORACLE_POOL.get("min", 1)),
                "max": int(_ORACLE_POOL.get("max", 10)),
            },
        },
    }
}

AUTH_USER_MODEL = "users.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
}

# Node frontend posts to paths without trailing slashes.
APPEND_SLASH = True

