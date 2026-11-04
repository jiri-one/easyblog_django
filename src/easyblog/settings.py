import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MEDIA_URL = os.getenv("MEDIA_URL", "/files/")
MEDIA_ROOT = os.getenv("MEDIA_ROOT", BASE_DIR / "files")

ALLOWED_HOSTS = ["127.0.0.1"]

INSTALLED_APPS = [
    "daphne",
    "jiri_one.apps.JiriOneConfig",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "graphene_django",
    "prose",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "easyblog.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "debug": True,
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "easyblog.wsgi.application"
ASGI_APPLICATION = "easyblog.asgi.application"

SYSTEM_ENV = os.environ.get("SYSTEM_ENV", None)
DB_USER = os.environ.get("DB_USER", None)
DB_PASS = os.environ.get("DB_PASS", None)
DB_NAME = os.environ.get("DB_NAME", None)

if SYSTEM_ENV == "PRODUCTION":
    with open(BASE_DIR / "secret_key.txt") as file:
        SECRET_KEY = file.read().strip()
    with open(BASE_DIR / "secret_github_key.txt") as file:
        SECRET_GITHUB_KEY = file.read().strip()
    ALLOWED_HOSTS = [".jiri.one"]
    DEBUG = False
    SECURE_HSTS_SECONDS = 1
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_PRELOAD = True
    # TLS terminates at the reverse proxy.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    STATIC_ROOT = os.getenv("STATIC_ROOT", "/srv/http/virtual/jiri.one/static")
    # Hashed URLs prevent stale assets after deployment.
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
        },
    }
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "OPTIONS": {
                "service": "easyblog_service",
                "passfile": ".easyblog_pgpass",
            },
        }
    }
    MEDIA_ROOT = os.getenv("MEDIA_ROOT", "/srv/http/virtual/jiri.one/files")

elif SYSTEM_ENV == "GITHUB_WORKFLOW":
    DEBUG = True
    SECRET_KEY = "TESTING_KEY"
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "github_actions",
            "USER": "postgres",
            "PASSWORD": "postgres",
            "HOST": "127.0.0.1",
            "PORT": "5432",
        }
    }

else:
    with open(BASE_DIR / "secret_key.txt") as file:
        SECRET_KEY = file.read().strip()
    DEBUG = True
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": DB_NAME,
            "USER": DB_USER,
            "PASSWORD": DB_PASS,
            "HOST": "127.0.0.1",
            "PORT": "5432",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "cs"

TIME_ZONE = "Europe/Prague"

USE_I18N = True

USE_TZ = True

DATE_FORMAT = "j. E, Y"

STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

POSTS_ON_PAGE = 10

GRAPHENE = {"SCHEMA": "jiri_one.schema.schema"}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {module} {message}",
            "style": "{",
        },
        "simple": {
            "format": "{levelname} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "simple",
        },
        "file": {
            "level": "ERROR",
            "class": "logging.FileHandler",
            "filename": "errors.log",
            "formatter": "verbose",
        },
    },
    "loggers": {
        "django": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": True,
        },
        "jiri_one": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": True,
        },
    },
}

FLUTTER_API_KEY = os.environ.get("FLUTTER_API_KEY")
FLUTTER_API_SECRET = os.environ.get("FLUTTER_API_SECRET")

TURNSTILE_SITE_KEY = os.getenv("TURNSTILE_SITE_KEY", "").strip()
TURNSTILE_SECRET_KEY = os.getenv("TURNSTILE_SECRET_KEY", "").strip()
TURNSTILE_SECRET_KEY_FILE = os.getenv("TURNSTILE_SECRET_KEY_FILE", "").strip()
if TURNSTILE_SECRET_KEY_FILE and not TURNSTILE_SECRET_KEY:
    try:
        TURNSTILE_SECRET_KEY = Path(TURNSTILE_SECRET_KEY_FILE).read_text().strip()
    except (OSError, UnicodeError):
        TURNSTILE_SECRET_KEY = ""
TURNSTILE_HOSTNAMES = [
    hostname.strip().lower().rstrip(".")
    for hostname in os.getenv("TURNSTILE_HOSTNAMES", "jiri.one,www.jiri.one").split(",")
    if hostname.strip()
]

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "unique-snowflake",
    }
}
