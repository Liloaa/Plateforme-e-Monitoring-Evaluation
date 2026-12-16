#!/bin/sh
# Démarrage d'un conteneur e-M&E : « web » (site) ou « taches » (imports RMA, alertes du lundi).
set -e

attendre_base() {
  # La base PostgreSQL peut mettre quelques secondes à accepter les connexions.
  python - <<'PY'
import os, sys, time
import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from django.db import connection
for i in range(30):
    try:
        connection.ensure_connection()
        sys.exit(0)
    except Exception as e:
        print(f"Base de données pas encore prête ({e.__class__.__name__}), nouvel essai…", flush=True)
        time.sleep(2)
print("La base de données ne répond pas.", flush=True)
sys.exit(1)
PY
}

case "$1" in
  web)
    attendre_base
    python manage.py migrate --noinput
    exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers "${EME_WORKERS:-3}" \
         --timeout 120 --access-logfile - --error-logfile -
    ;;
  taches)
    attendre_base
    # Attendre que le conteneur web ait appliqué les migrations.
    sleep "${EME_DELAI_TACHES:-15}"
    exec python manage.py executer_taches
    ;;
  *)
    exec "$@"
    ;;
esac
