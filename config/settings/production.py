from .base import *  # noqa: F403
from .base import APP_CONFIG

DEBUG = False

_django = APP_CONFIG.get("django") or {}

ALLOWED_HOSTS = list(_django.get("allowed_hosts") or [])

CORS_ALLOWED_ORIGINS = list(_django.get("cors_allowed_origins") or [])

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
