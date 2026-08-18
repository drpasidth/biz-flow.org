import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-accounting-conversion-key')
DEBUG = os.environ.get('DJANGO_DEBUG', 'True').lower() in ('1', 'true', 'yes')
ALLOWED_HOSTS = ['*']

# Required on HTTPS production (fixes fetch POST returning HTML CSRF 403 page)
_csrf_origins = os.environ.get('CSRF_TRUSTED_ORIGINS', '')
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in _csrf_origins.split(',') if origin.strip()]
_site_url = os.environ.get('SITE_URL', '').strip().rstrip('/')
if _site_url and _site_url not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(_site_url)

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
    'accounting.middleware.TenantMiddleware',
    'accounting.middleware.IdleSessionMiddleware',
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
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'accounting2_db',
        'USER': 'root',
        'PASSWORD': 'pS@0922648640Sp',
        'HOST': '178.128.92.242',
        'PORT': '5432',
    }
}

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

CSRF_TRUSTED_ORIGINS = ['https://biz-flow.org', 'https://www.biz-flow.org']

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
    'http://137.184.86.182:5678/webhook/invoice-ocr',
).strip()
N8N_INVOICE_OCR_TIMEOUT = int(os.environ.get('N8N_INVOICE_OCR_TIMEOUT', '120') or 120)
N8N_INVOICE_OCR_FILE_FIELD = os.environ.get('N8N_INVOICE_OCR_FILE_FIELD', 'data').strip() or 'data'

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
