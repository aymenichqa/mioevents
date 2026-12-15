#!/usr/bin/env bash
# Sauvegarde la base PostgreSQL de la pile Docker dans sauvegardes/.
# Lecture seule sur la base : aucune donnée n'est modifiée.
set -euo pipefail

RACINE="$(cd "$(dirname "$0")/.." && pwd)"
DOSSIER="$RACINE/sauvegardes"
FICHIER="$DOSSIER/mio-$(date +%Y%m%d-%H%M%S).dump"

cd "$RACINE"

if ! docker compose ps --status running --services | grep -qx db; then
  echo "le service db n'est pas démarré : lancer docker compose up -d" >&2
  exit 1
fi

mkdir -p "$DOSSIER"
docker compose exec -T db pg_dump -U mio -d mio --format=custom --no-owner > "$FICHIER"

if [ ! -s "$FICHIER" ]; then
  echo "sauvegarde vide : rien n'a été écrit" >&2
  exit 1
fi

if ! docker compose exec -T db pg_restore --list < "$FICHIER" >/dev/null; then
  echo "sauvegarde illisible par pg_restore" >&2
  exit 1
fi

echo "sauvegarde : $FICHIER"
echo "taille : $(du -h "$FICHIER" | cut -f1)"
echo "restauration : bash scripts/restaurer_base.sh $FICHIER"
