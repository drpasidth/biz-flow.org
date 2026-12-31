import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (no extra dependency). Does not override existing env."""
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ[key] = value


_load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '').strip()
DEBUG = os.environ.get('DJANGO_DEBUG', 'False').lower() in ('1', 'true', 'yes')
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = 'django-insecure-dev-only-change-me'
    else:
        raise ImproperlyConfigured('DJANGO_SECRET_KEY is required when DEBUG=False')

_raw_hosts = os.environ.get('DJANGO_ALLOWED_HOSTS', '').strip()
if _raw_hosts:
    ALLOWED_HOSTS = [h.strip() for h in _raw_hosts.split(',') if h.strip()]
elif DEBUG:
    ALLOWED_HOSTS = ['localhost', '127.0.0.1', '[::1]']
else:
    ALLOWED_HOSTS = ['biz-flow.org', 'www.biz-flow.org']

# Required on HTTPS production (fixes fetch POST returning HTML CSRF 403 page)
_csrf_origins = [
    origin.strip()
    for origin in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
]
_site_url = os.environ.get('SITE_URL', 'https://biz-flow.org').strip().rstrip('/')
for origin in (_site_url, 'https://biz-flow.org', 'https://www.biz-flow.org'):
    if origin and origin not in _csrf_origins:
        _csrf_origins.append(origin)
CSRF_TRUSTED_ORIGINS = _csrf_origins

# Behind nginx / reverse proxy (HTTPS)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'accounting.apps.AccountingConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'accounting.security_headers.SecurityHeadersMiddleware',
    'accounting.middleware.TenantMiddleware',
    'accounting.middleware.TenantDateFormatMiddleware',
    'accounting.middleware.IdleSessionMiddleware',
    'accounting.middleware.RequireElevated2FAMiddleware',
    'accounting.middleware.UILanguageMiddleware',
    'accounting.permission_middleware.FeaturePermissionMiddleware',
    'accounting.middleware.PackageLockMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'accounting.context_processors.fiscal_year',
                'accounting.context_processors.quick_tutorials',
                'accounting.context_processors.ui_language',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

DATABASES = {
    'default': {
        'ENGINE': os.environ.get('DB_ENGINE', 'django.db.backends.postgresql'),
        'NAME': os.environ.get('DB_NAME', 'accounting2_db'),
        'USER': os.environ.get('DB_USER', 'root'),
        'PASSWORD': os.environ.get('DB_PASSWORD', ''),
        'HOST': os.environ.get('DB_HOST', '127.0.0.1'),
        'PORT': os.environ.get('DB_PORT', '5432'),
    }
}
if not DEBUG and not DATABASES['default']['PASSWORD']:
    raise ImproperlyConfigured('DB_PASSWORD is required when DEBUG=False')

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'th'
TIME_ZONE = 'Asia/Bangkok'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Superuser panel → GitHub code repository (token is read from env/.env, never stored in DB)
GITHUB_REPO_URL = os.environ.get('GITHUB_REPO_URL', '').strip()   # blank = use git remote "origin"
GITHUB_BRANCH = os.environ.get('GITHUB_BRANCH', '').strip()       # blank = current branch
GITHUB_TOKEN = os.environ.get('GITHUB_TOKEN', '').strip()
GITHUB_REPO_PATH = os.environ.get('GITHUB_REPO_PATH', '').strip() or str(BASE_DIR)
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGOUT_REDIRECT_URL = '/'
LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'

# Idle timeout: log out after 15 minutes with no request / no mouse-keyboard activity
SESSION_IDLE_SECONDS = 15 * 60
SESSION_COOKIE_AGE = SESSION_IDLE_SECONDS
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_HTTPONLY = False  # JS needs CSRF token for AJAX
CSRF_COOKIE_SAMESITE = 'Lax'

# Harden cookies / transport when not in local DEBUG
from config.https_enforce import apply_https_settings  # noqa: E402

apply_https_settings(globals())

# Google Sign-In (OAuth 2.0 Client ID → type "Web application")
# In Google Cloud Console add EXACTLY:
#
# Authorized JavaScript origins:
#   https://biz-flow.org
#
# Authorized redirect URIs:
#   https://biz-flow.org/register/google/callback/
#
GOOGLE_CLIENT_ID = os.environ.get(
    'GOOGLE_CLIENT_ID',
    '207079419082-6cmpkmoiurv57pa4de18j6fml1k9seir.apps.googleusercontent.com',
).strip()
GOOGLE_REDIRECT_URI = os.environ.get(
    'GOOGLE_REDIRECT_URI',
    'https://biz-flow.org/register/google/callback/',
).strip()

# Public site URL (emails / absolute links)
SITE_URL = os.environ.get('SITE_URL', 'https://biz-flow.org').strip().rstrip('/')
# Optional LAN/public base for mobile QR handoff (camera attach). Empty = use request host.
MOBILE_BASE_URL = os.environ.get('MOBILE_BASE_URL', '').strip().rstrip('/')

# n8n invoice OCR → journal draft (AI-OCR feature)
N8N_INVOICE_OCR_WEBHOOK_URL = os.environ.get(
    'N8N_INVOICE_OCR_WEBHOOK_URL',
    '',
).strip()
N8N_INVOICE_OCR_TIMEOUT = int(os.environ.get('N8N_INVOICE_OCR_TIMEOUT', '120') or 120)
N8N_INVOICE_OCR_FILE_FIELD = os.environ.get('N8N_INVOICE_OCR_FILE_FIELD', 'data').strip() or 'data'
# Lab-only escape hatch — never enable in production.
ALLOW_INSECURE_OCR_WEBHOOK = os.environ.get('ALLOW_INSECURE_OCR_WEBHOOK', 'false').lower() in (
    '1', 'true', 'yes',
)

# n8n AI Accounting Advisor chat (separate from OCR)
N8N_AI_CHAT_WEBHOOK_URL = os.environ.get('N8N_AI_CHAT_WEBHOOK_URL', '').strip()
N8N_AI_CHAT_COA_INGEST_WEBHOOK_URL = os.environ.get('N8N_AI_CHAT_COA_INGEST_WEBHOOK_URL', '').strip()
N8N_AI_CHAT_TIMEOUT = int(os.environ.get('N8N_AI_CHAT_TIMEOUT', '120') or 120)
ALLOW_INSECURE_AI_CHAT_WEBHOOK = os.environ.get('ALLOW_INSECURE_AI_CHAT_WEBHOOK', 'false').lower() in (
    '1', 'true', 'yes',
)

# Optional override for package-signup admin notify (in addition to AppSetting + superusers)
PACKAGE_SIGNUP_NOTIFY_EMAIL = os.environ.get('PACKAGE_SIGNUP_NOTIFY_EMAIL', '').strip()

# Django default mail fallback (platform emails prefer AppSetting SMTP)
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', 'true').lower() in ('1', 'true', 'yes')
EMAIL_USE_SSL = os.environ.get('EMAIL_USE_SSL', 'false').lower() in ('1', 'true', 'yes')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'noreply@biz-flow.org')

# Media prefixes that remain publicly readable (storefront assets)
PUBLIC_MEDIA_PREFIXES = (
    'products/',
    'ecommerce/',
    'legal/',
)

# Admin URL path (trailing slash). Example: DJANGO_ADMIN_URL=bf-admin/
_admin_url = os.environ.get('DJANGO_ADMIN_URL', 'admin/').strip().strip('/') or 'admin'
ADMIN_URL = f'{_admin_url}/'

# Superuser 2FA — required for elevated accounts in production by default
TWO_FACTOR_ISSUER = os.environ.get('TWO_FACTOR_ISSUER', 'Biz-Flow').strip() or 'Biz-Flow'
TWO_FACTOR_ALLOW_STAFF = os.environ.get('TWO_FACTOR_ALLOW_STAFF', 'false').lower() in ('1', 'true', 'yes')
REQUIRE_SUPERUSER_2FA = os.environ.get(
    'REQUIRE_SUPERUSER_2FA',
    'true' if not DEBUG else 'false',
).lower() in ('1', 'true', 'yes')
# Optional dedicated Fernet key (url-safe base64 32 bytes). Default: derived from SECRET_KEY.
SECRETS_FERNET_KEY = os.environ.get('SECRETS_FERNET_KEY', '').strip()
