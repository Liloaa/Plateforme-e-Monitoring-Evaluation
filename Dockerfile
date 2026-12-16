# Image de l'application e-M&E (site web et traitement des tâches de fond).

# Étape 1 : construction des écrans React (frontend/) -> static/frontend/app.js
FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Étape 2 : application Django
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Indian/Antananarivo

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Écrans React fraîchement construits (remplacent la version déjà présente dans static/frontend/).
COPY --from=frontend /static/frontend/ /app/static/frontend/

# Fichiers écrits sous Windows : retirer les fins de ligne CRLF du script (sinon « no such file or directory »).
RUN sed -i 's/\r$//' docker/entrypoint.sh && chmod +x docker/entrypoint.sh \
    # Fichiers statiques rassemblés une fois pour toutes dans l'image.
    && EME_DEBUG=0 EME_SECRET_KEY=construction python manage.py collectstatic --noinput \
    # Compte système sans droits d'administration pour faire tourner l'application.
    && useradd --create-home --uid 1000 eme \
    && mkdir -p /app/media /app/donnees_test && chown -R eme:eme /app/media /app/donnees_test

USER eme
EXPOSE 8000
ENTRYPOINT ["sh", "/app/docker/entrypoint.sh"]
CMD ["web"]
