"""
Django settings for mika project.

A local demo project: SQLite, Django templates, console email by default, and
no JavaScript anywhere except the reCAPTCHA widget on the signup page.

Nothing secret lives in this file. Values are read from the environment, which
is populated from a local ``.env`` (git-ignored) — see ``.env.example``.
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# --------------------------------------------------------------- env file --


def load_env(path):
    """Read KEY=VALUE pairs from a .env file into os.environ.

    Deliberately tiny: one less dependency to install, and it keeps the
    secrets story explicit instead of magic. Real environment variables always
    win, so the same code works locally and in CI.
    """
    if not path.exists():
        return
    for raw in path.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        value = value.strip().strip('"').strip("'")
        if not value:
            # "KEY=" means "not configured", so the default below still applies.
            continue
        os.environ.setdefault(key.strip(), value)


load_env(BASE_DIR / '.env')


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in {'1', 'true', 'yes', 'on'}


# ------------------------------------------------------------------ core ---

# SECURITY WARNING: the fallback is for local development only.
SECRET_KEY = os.environ.get(
    'SECRET_KEY', 'django-insecure-b3)i7+a8=i9-p#l(uju_+sde3^k9+rwilbyd&2vah0%4@b10$_'
)

DEBUG = env_bool('DEBUG', True)

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get('ALLOWED_HOSTS', '*').split(',')
    if host.strip()
]


# ---------------------------------------------------------------- apps -----

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'core',
    'tasks',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'mika.urls'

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
                'core.context_processors.nav',
            ],
        },
    },
]

WSGI_APPLICATION = 'mika.wsgi.application'


# ---------------------------------------------------------------- database -

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# --------------------------------------------------------------- passwords -

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# The suite creates dozens of users and hashes an OTP per signup. PBKDF2 makes
# that take minutes; a fast hasher keeps `manage.py test` quick. Tests only.
if 'test' in sys.argv:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']


# ------------------------------------------------------------- localisation -

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'Asia/Yangon'

USE_I18N = True

USE_TZ = True


# ------------------------------------------------------------------ static -

STATIC_URL = 'static/'

STATICFILES_DIRS = [BASE_DIR / 'static']

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ------------------------------------------------------------ authentication

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'home'
LOGOUT_REDIRECT_URL = 'login'


# ------------------------------------------------------------------- email -

# Console by default: the verification code prints to the terminal, so the
# project runs with zero setup. Set EMAIL_BACKEND in .env to switch to SMTP.
#
# Django 6.1 reads mail configuration from MAILERS. The legacy EMAIL_HOST_USER
# style settings are ignored once MAILERS exists, which is why the SMTP options
# have to be nested under OPTIONS here.

MAIL_BACKEND = os.environ.get(
    'EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend'
)

if MAIL_BACKEND.endswith('smtp.EmailBackend'):
    MAILERS = {
        'default': {
            'BACKEND': MAIL_BACKEND,
            'OPTIONS': {
                'host': os.environ.get('EMAIL_HOST', 'smtp.gmail.com'),
                'port': int(os.environ.get('EMAIL_PORT', '587')),
                'username': os.environ.get('EMAIL_HOST_USER', ''),
                'password': os.environ.get('EMAIL_HOST_PASSWORD', ''),
                'use_tls': env_bool('EMAIL_USE_TLS', True),
            },
        },
    }
else:
    MAILERS = {'default': {'BACKEND': MAIL_BACKEND}}

DEFAULT_FROM_EMAIL = os.environ.get(
    'DEFAULT_FROM_EMAIL', 'Mika <no-reply@mika.local>'
)


# --------------------------------------------------------------- reCAPTCHA -

# Google's public v2 test keys. The widget renders and always passes, so the
# demo works without shipping a real secret. Override both in .env to use your
# own pair.
RECAPTCHA_TEST_SITE_KEY = '6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI'
RECAPTCHA_TEST_SECRET_KEY = '6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe'

RECAPTCHA_SITE_KEY = os.environ.get('RECAPTCHA_SITE_KEY', RECAPTCHA_TEST_SITE_KEY)
RECAPTCHA_SECRET_KEY = os.environ.get(
    'RECAPTCHA_SECRET_KEY', RECAPTCHA_TEST_SECRET_KEY
)

# Kill switch. Disabled automatically while running tests (see core/tests.py).
RECAPTCHA_ENABLED = env_bool('RECAPTCHA_ENABLED', True)


# --------------------------------------------------------- email OTP rules -

OTP_LENGTH = 6
OTP_TTL_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 60

# Signups allowed per IP per hour. Raise it in .env for a shared network.
SIGNUP_RATE_LIMIT = int(os.environ.get('SIGNUP_RATE_LIMIT', '5'))
