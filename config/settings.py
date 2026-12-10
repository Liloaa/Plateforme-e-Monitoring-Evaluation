"""
Paramètres du projet e-M&E (Django 5.2).

Les valeurs sensibles (clé secrète, base de données, email) sont lues dans les
variables d'environnement. En développement, sans variable, e-M&E utilise
SQLite et affiche les emails dans la console.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("EME_SECRET_KEY", "dev-uniquement-a-remplacer-en-production")
DEBUG = os.environ.get("EME_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("EME_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "simple_history",
    # Applications e-M&E (voir le diagramme de composants)
    "comptes",
    "referentiels",
    "activites",
    "budget",
    "rma",
    "recommandations",
    "imports",
    "tableaux_de_bord",
    "alertes",
    "journal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    "comptes.middleware.ChangementMotDePasseObligatoireMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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

# Base de données : PostgreSQL si EME_DB_NAME est défini, sinon SQLite (développement).
if os.environ.get("EME_DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["EME_DB_NAME"],
            "USER": os.environ.get("EME_DB_USER", "eme"),
            "PASSWORD": os.environ.get("EME_DB_PASSWORD", ""),
            "HOST": os.environ.get("EME_DB_HOST", "localhost"),
            "PORT": os.environ.get("EME_DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "comptes.Utilisateur"

# RG15 : mot de passe d'au moins 10 caractères, différent de l'email.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# RG17 : session fermée après 1 heure d'inactivité (le délai repart à chaque action).
SESSION_COOKIE_AGE = 3600
SESSION_SAVE_EVERY_REQUEST = True

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Indian/Antananarivo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "media/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Emails : console en développement, SMTP de l'UCP en production.
EMAIL_BACKEND = os.environ.get("EME_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EME_EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EME_EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EME_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EME_EMAIL_PASSWORD", "")
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = os.environ.get("EME_EMAIL_FROM", "e-M&E <no-reply@ucp.mg>")

# Production : HTTPS obligatoire.
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
