"""
Paramètres du projet e-M&E (Django 5.2).

Les valeurs sensibles (clé secrète, base de données, email) sont lues dans les
variables d'environnement. En développement, sans variable, e-M&E utilise
SQLite et affiche les emails dans la console.
"""
import os
import sys
from pathlib import Path as _Path

# Réglages locaux facultatifs : fichier .env à côté de manage.py (une ligne CLE=valeur).
# Les variables déjà définies dans l'environnement restent prioritaires. Le fichier n'est jamais versionné.
_env = _Path(__file__).resolve().parent.parent / ".env"
if _env.exists():
    for _ligne in _env.read_text(encoding="utf-8").splitlines():
        _ligne = _ligne.strip()
        if _ligne and not _ligne.startswith("#") and "=" in _ligne:
            _cle, _valeur = _ligne.split("=", 1)
            os.environ.setdefault(_cle.strip(), _valeur.strip().strip('"').strip("'"))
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
    "rest_framework",
    # Applications e-M&E (voir le diagramme de composants)
    "comptes",
    "referentiels",
    "activites",
    "budget",
    "rma",
    "recommandations",
    "imports",
    "tableaux_de_bord",
    "api",
    "alertes",
    "journal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Sert les fichiers statiques (Bootstrap, Chart.js, carte) sans serveur web séparé (Docker).
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    "comptes.middleware.ChangementMotDePasseObligatoireMiddleware",
    "comptes.middleware.DoubleAuthentificationMiddleware",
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
                "activites.context_processors.a_valider",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Base de données : PostgreSQL si EME_DB_NAME est défini, sinon SQLite (développement).
# PostgreSQL si un nom de base est donné. Les variables POSTGRES_* (celles de l'image Docker officielle)
# sont acceptées aussi : avec Docker, base et application lisent ainsi le même fichier .env.docker.
_db = lambda cle, pg, defaut="": os.environ.get(cle) or os.environ.get(pg) or defaut
if _db("EME_DB_NAME", "POSTGRES_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _db("EME_DB_NAME", "POSTGRES_DB"),
            "USER": _db("EME_DB_USER", "POSTGRES_USER", "eme"),
            "PASSWORD": _db("EME_DB_PASSWORD", "POSTGRES_PASSWORD"),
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
    {"NAME": "comptes.securite.LettresEtChiffresValidator"},
]

# RG26 : double authentification obligatoire. Désactivable seulement pour les tests automatiques
# (ils se connectent sans téléphone) ; les tests de comptes/ la réactivent.
DOUBLE_AUTHENTIFICATION = os.environ.get("EME_DOUBLE_AUTH", "1") == "1"
if len(sys.argv) > 1 and sys.argv[1] == "test":
    DOUBLE_AUTHENTIFICATION = False

# RG17 : session fermée après 1 heure d'inactivité (le délai repart à chaque action).
SESSION_COOKIE_AGE = 3600
SESSION_SAVE_EVERY_REQUEST = True

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Indian/Antananarivo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Hors développement : fichiers compressés avec une empreinte dans le nom (cache navigateur sûr).
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage" if DEBUG
                    else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "media/"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "accueil"
LOGOUT_REDIRECT_URL = "login"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Emails : console en développement, SMTP de l'UCP en production.
# Sans serveur d'envoi (EME_EMAIL_HOST), les e-mails sont seulement affichés dans le terminal du runserver.
EMAIL_BACKEND = os.environ.get("EME_EMAIL_BACKEND") or (
    "django.core.mail.backends.smtp.EmailBackend" if os.environ.get("EME_EMAIL_HOST")
    else "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EME_EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EME_EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EME_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EME_EMAIL_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EME_EMAIL_TLS", "1") == "1"
EMAIL_TIMEOUT = 20
# Adresse de la plateforme, pour les liens des e-mails envoyés par les tâches de fond (alertes).
EME_URL_BASE = os.environ.get("EME_URL_BASE", "http://127.0.0.1:8000")
DEFAULT_FROM_EMAIL = os.environ.get("EME_EMAIL_FROM", "e-M&E <no-reply@ucp.mg>")

# Adresses autorisées pour les formulaires (obligatoire derrière un proxy ou un port différent), ex.
# EME_CSRF_TRUSTED_ORIGINS=http://localhost:8000,https://eme.ucp.mg
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("EME_CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# Production derrière HTTPS : cookies sécurisés, redirection vers https, HSTS.
# EME_HTTPS=0 pour une démonstration en http (Docker sur un poste, réseau local) : jamais sur Internet.
EME_HTTPS = os.environ.get("EME_HTTPS", "0" if DEBUG else "1") == "1"
if EME_HTTPS:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# API REST (écrans React) : même session que le site, donc même connexion en deux étapes et mêmes droits.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "COERCE_DECIMAL_TO_STRING": False,
}

# Journal des erreurs : en production (DEBUG=0), Django n'affiche plus rien par défaut. Ces réglages écrivent
# chaque erreur serveur (500) avec sa trace, et les avertissements d'e-ME, dans la sortie du conteneur :
# « docker compose logs web » ou « docker compose logs taches » permet alors de comprendre une panne.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{asctime} {levelname} {name} : {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "eme": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
