#!/bin/sh
# Sauvegarde automatique quotidienne d'e-M&E (décision Q15 du 16/12/2026) : service « sauvegarde » de docker-compose.
# Une fois par jour, dès que possible (le PC peut être allumé tard) : base PostgreSQL + pièces justificatives,
# dans sauvegardes/auto/ sur le PC. Les EME_SAUVEGARDE_JOURS derniers jours sont gardés (14 par défaut).
# Le dossier « sauvegardes » contient les données de l'UCP : le copier chaque semaine sur un disque externe.
set -u
DOSSIER=/sauvegardes/auto
GARDER=${EME_SAUVEGARDE_JOURS:-14}
export PGHOST=${PGHOST:-db}
export PGPASSWORD="$POSTGRES_PASSWORD"
mkdir -p "$DOSSIER"
echo "Sauvegarde automatique : une fois par jour, ${GARDER} jours gardés, dans sauvegardes/auto"
sleep "${EME_SAUVEGARDE_ATTENTE:-120}"   # laisser démarrer la base et l'application

sauvegarder() {
  jour=$(date +%Y-%m-%d)
  sql="$DOSSIER/eme_$jour.sql.gz"
  pieces="$DOSSIER/pieces_$jour.tar.gz"
  if [ -s "$sql" ] && [ -s "$pieces" ]; then
    return 0
  fi

  if [ ! -s "$sql" ]; then
    tmp=$(mktemp "$DOSSIER/.eme_$jour.XXXXXX") || return 1
    if ! pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" -f "$tmp" || ! gzip -f "$tmp" || ! mv "$tmp.gz" "$sql"; then
      rm -f "$tmp" "$tmp.gz"
      echo "$(date '+%d/%m/%Y %H:%M') Échec de la sauvegarde PostgreSQL"
      return 1
    fi
  fi

  if [ ! -s "$pieces" ]; then
    tmp=$(mktemp "$DOSSIER/.pieces_$jour.XXXXXX") || return 1
    if ! tar -czf "$tmp" -C /media . || ! mv "$tmp" "$pieces"; then
      rm -f "$tmp"
      echo "$(date '+%d/%m/%Y %H:%M') Échec de la sauvegarde des pièces justificatives"
      return 1
    fi
  fi
  echo "$(date '+%d/%m/%Y %H:%M') sauvegarde faite : eme_$jour.sql.gz et pieces_$jour.tar.gz"
  # On ne garde que les GARDER plus récentes de chaque sorte.
  ls -1t "$DOSSIER"/eme_*.sql.gz 2>/dev/null | tail -n +"$((GARDER + 1))" | xargs -r rm -f
  ls -1t "$DOSSIER"/pieces_*.tar.gz 2>/dev/null | tail -n +"$((GARDER + 1))" | xargs -r rm -f
}

while true; do
  if sauvegarder; then
    [ "${EME_SAUVEGARDE_UNE_FOIS:-0}" = "1" ] && exit 0
  else
    [ "${EME_SAUVEGARDE_UNE_FOIS:-0}" = "1" ] && exit 1
    echo "Nouvel essai dans une heure"
  fi
  sleep 3600
done
