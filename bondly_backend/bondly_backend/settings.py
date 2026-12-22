"""
Bondly Django Backend — Settings
Supports SQLite (dev/test) and PostgreSQL/Neon (prod) via DATABASE_URL.
Firebase Admin SDK configured via .env (credentials path or individual vars).
"""

import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# ── Load .env ─────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

_RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == 'test'

# ── Security ──────────────────────────────────────────────────────────
_DEFAULT_INSECURE_KEY = 'django-insecure-change-me-in-production'
SECRET_KEY = os.environ.get('SECRET_KEY', _DEFAULT_INSECURE_KEY)
DEBUG = os.environ.get('DEBUG', 'True').lower() in ('true', '1', 'yes')

_raw_hosts = os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1')
ALLOWED_HOSTS = [h.strip() for h in _raw_hosts.split(',') if h.strip()]

if not DEBUG and not _RUNNING_TESTS:
    if SECRET_KEY == _DEFAULT_INSECURE_KEY or len(SECRET_KEY) < 32:
        raise ImproperlyConfigured(
            'SECRET_KEY must be set to a strong >=32 char secret when DEBUG=False.'
        )
    if not ALLOWED_HOSTS:
        raise ImproperlyConfigured(
            'ALLOWED_HOSTS must contain at least one host when DEBUG=False.'
        )

# ── Installed Apps ─────────────────────────────────────────────────────
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party
    'rest_framework',
    'corsheaders',
    # Bondly Apps
    'apps.users',
    'apps.rooms',
    'apps.calls',
    'apps.kyc',
    'apps.payments',
    'apps.withdrawals',
    'apps.wallet',
]

# ── Middleware ────────────────────────────────────────────────────────
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',        # static files in prod
    'corsheaders.middleware.CorsMiddleware',              # CORS — must be before CommonMiddleware
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'bondly_backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'bondly_backend.wsgi.application'


# ── Database ──────────────────────────────────────────────────────────
def parse_database_url(database_url: str) -> dict:
    """Parse a postgres:// / postgresql:// URL (including Neon pooled URLs).

    Handles percent-encoded credentials, explicit ports, and query parameters
    (without leaking ?sslmode=require into NAME), and enforces TLS sslmode.
    """
    parsed = urlsplit(database_url.strip())
    if parsed.scheme not in ('postgres', 'postgresql'):
        raise ValueError(f'Unsupported database scheme: {parsed.scheme}')
    db_name = unquote(parsed.path.lstrip('/'))
    if not parsed.hostname or not db_name:
        raise ValueError('DATABASE_URL must include both hostname and database name.')

    query_params = dict(parse_qsl(parsed.query, keep_blank_values=False))
    sslmode = query_params.pop('sslmode', None) or 'require'
    options = {'sslmode': sslmode}
    if 'connect_timeout' in query_params:
        options['connect_timeout'] = int(query_params.pop('connect_timeout'))

    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': db_name,
        'USER': unquote(parsed.username or ''),
        'PASSWORD': unquote(parsed.password or ''),
        'HOST': parsed.hostname,
        'PORT': str(parsed.port or 5432),
        'CONN_MAX_AGE': int(os.environ.get('DB_CONN_MAX_AGE', '60')),
        'CONN_HEALTH_CHECKS': True,
        'OPTIONS': options,
    }


DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
_REQUIRE_POSTGRES = bool(
    os.environ.get('RENDER')
    or os.environ.get('REQUIRE_POSTGRES', '').lower() in ('true', '1', 'yes')
)

if _REQUIRE_POSTGRES and not _RUNNING_TESTS and not DATABASE_URL.startswith('postgres'):
    raise ImproperlyConfigured(
        'A PostgreSQL DATABASE_URL is required in deployed environments (SQLite fallback is disabled).'
    )

if DATABASE_URL and DATABASE_URL.startswith('postgres'):
    DATABASES = {'default': parse_database_url(DATABASE_URL)}
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# ── Auth ──────────────────────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# ── Internationalisation ──────────────────────────────────────────────
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

# ── Static / Media ────────────────────────────────────────────────────
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
# Django 5.1+ removed STATICFILES_STORAGE; storages are configured via the
# STORAGES mapping. WhiteNoise keeps compressed, hashed manifest serving.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'mediafiles'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ── Django REST Framework ─────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'apps.users.authentication.FirebaseAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
}

# ── CORS ──────────────────────────────────────────────────────────────
_cors_origins = os.environ.get(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:3000,http://localhost:5000,http://localhost:8080',
)
CORS_ALLOWED_ORIGINS = [o.strip() for o in _cors_origins.split(',') if o.strip()]

if DEBUG:
    CORS_ALLOW_ALL_ORIGINS = True
else:
    CORS_ALLOW_ALL_ORIGINS = False

CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
]

# ── CSRF & HTTPS Production Posture ───────────────────────────────────
_raw_csrf_origins = os.environ.get('CSRF_TRUSTED_ORIGINS', '')
if _raw_csrf_origins.strip():
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in _raw_csrf_origins.split(',') if o.strip()]
else:
    CSRF_TRUSTED_ORIGINS = [
        f'https://{h}' for h in ALLOWED_HOSTS if h not in ('localhost', '127.0.0.1')
    ]
    if DEBUG:
        CSRF_TRUSTED_ORIGINS += [
            'http://localhost:8000',
            'http://127.0.0.1:8000',
        ]

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', 'True').lower() in ('true', '1', 'yes')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '300'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_REFERRER_POLICY = 'same-origin'
    SECURE_CONTENT_TYPE_NOSNIFF = True

# ── Firebase Admin SDK ────────────────────────────────────────────────
FIREBASE_CREDENTIALS_PATH = os.environ.get('FIREBASE_CREDENTIALS_PATH', '')
FIREBASE_PROJECT_ID = os.environ.get('FIREBASE_PROJECT_ID', 'bondly-app-dev-2026-677e5')
FIREBASE_PRIVATE_KEY_ID = os.environ.get('FIREBASE_PRIVATE_KEY_ID', '')
FIREBASE_PRIVATE_KEY = os.environ.get('FIREBASE_PRIVATE_KEY', '').replace('\\n', '\n')
FIREBASE_CLIENT_EMAIL = os.environ.get('FIREBASE_CLIENT_EMAIL', '')
FIREBASE_CLIENT_ID = os.environ.get('FIREBASE_CLIENT_ID', '')
FIREBASE_CLIENT_CERT_URL = os.environ.get('FIREBASE_CLIENT_CERT_URL', '')

# ── Agora ─────────────────────────────────────────────────────────────
AGORA_APP_ID = os.environ.get('AGORA_APP_ID', '')
AGORA_APP_CERTIFICATE = os.environ.get('AGORA_APP_CERTIFICATE', '')
# Agora Notifications customer key/secret. The secret verifies raw
# HMAC/SHA1 and HMAC/SHA256 callback signatures.
AGORA_CUSTOMER_KEY = os.environ.get('AGORA_CUSTOMER_KEY', '')
AGORA_CUSTOMER_SECRET = os.environ.get('AGORA_CUSTOMER_SECRET', '')

# Call billing is disabled by default until product pricing is formally approved.
CALL_BILLING_ENABLED = os.environ.get('CALL_BILLING_ENABLED', 'False').lower() in ('true', '1', 'yes')
CALL_AUDIO_TOKENS_PER_MIN = int(os.environ.get('CALL_AUDIO_TOKENS_PER_MIN', '10'))
CALL_VIDEO_TOKENS_PER_MIN = int(os.environ.get('CALL_VIDEO_TOKENS_PER_MIN', '20'))

# ── Razorpay ──────────────────────────────────────────────────────────
RAZORPAY_KEY_ID = os.environ.get('RAZORPAY_KEY_ID', '')
RAZORPAY_KEY_SECRET = os.environ.get('RAZORPAY_KEY_SECRET', '')
RAZORPAY_WEBHOOK_SECRET = os.environ.get('RAZORPAY_WEBHOOK_SECRET', '')

# New-account signup bonus is opt-in and gated by Firebase account creation time.
WALLET_SIGNUP_BONUS_FROM = os.environ.get('WALLET_SIGNUP_BONUS_FROM', '')
WALLET_SIGNUP_BONUS_TOKENS = int(os.environ.get('WALLET_SIGNUP_BONUS_TOKENS', '50'))

# ── Persona (KYC) ─────────────────────────────────────────────────────
PERSONA_API_KEY = os.environ.get('PERSONA_API_KEY', '')
PERSONA_TEMPLATE_ID = os.environ.get('PERSONA_TEMPLATE_ID', '')

# ── Logging ───────────────────────────────────────────────────────────
LOG_LEVEL = os.environ.get('LOG_LEVEL', 'DEBUG' if DEBUG else 'INFO').upper()

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'structured': {
            'format': 'level={levelname} time={asctime} module={module} msg="{message}"',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'structured',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'apps': {
            'handlers': ['console'],
            'level': LOG_LEVEL,
            'propagate': False,
        },
    },
}
