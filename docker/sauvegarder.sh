#!/usr/bin/env bash
# Sauvegarde e-M&E (Docker) : base PostgreSQL + pièces justificatives, dans le dossier « sauvegardes ».
# À lancer depuis le dossier du projet, dans Git Bash :   bash docker/sauvegarder.sh
# Le dossier « sauvegardes » contient les données de l'UCP : le copier sur un disque externe ou un partage sécurisé,
# ne jamais l'envoyer par e-mail ni le mettre dans Git.
set -euo pipefail
jour=$(date +%Y-%m-%d_%Hh%M)
mkdir -p sauvegardes
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "sauvegardes/eme_${jour}.sql"
docker compose cp web:/app/media "sauvegardes/pieces_${jour}"
echo "Sauvegarde faite : sauvegardes/eme_${jour}.sql et sauvegardes/pieces_${jour}/"
# On garde les 10 dernières sauvegardes (base et pièces).
ls -1t sauvegardes/eme_*.sql | tail -n +11 | while read -r f; do rm -f "$f"; done
ls -1dt sauvegardes/pieces_* | tail -n +11 | while read -r d; do rm -rf "$d"; done
