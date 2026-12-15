#!/usr/bin/env bash
# Restaure une sauvegarde dans la base PostgreSQL de la pile Docker.
# Écriture en base : la commande demande « oui », et remplace le contenu actuel.
set -euo pipefail

RACINE="$(cd "$(dirname "$0")/.." && pwd)"

if [ "$#" -ne 1 ]; then
  echo "usage : bash scripts/restaurer_base.sh sauvegardes/mio-<date>.dump" >&2
  exit 1
fi

FICHIER="$1"
if [ ! -s "$FICHIER" ]; then
  echo "fichier absent ou vide : $FICHIER" >&2
  exit 1
fi

cd "$RACINE"

if ! docker compose ps --status running --services | grep -qx db; then
  echo "le service db n'est pas démarré : lancer docker compose up -d" >&2
  exit 1
fi

if ! docker compose exec -T db pg_restore --list < "$FICHIER" >/dev/null; then
  echo "fichier illisible par pg_restore : ce n'est pas une sauvegarde au format custom" >&2
  exit 1
fi

echo "cette commande remplace tout le contenu de la base mio par : $FICHIER"
printf 'taper oui pour continuer : '
read -r reponse
if [ "$reponse" != "oui" ]; then
  echo "arrêt : la base n'a pas été modifiée"
  exit 1
fi

docker compose exec -T db pg_restore -U mio -d mio --clean --if-exists --no-owner < "$FICHIER"
echo "restauration terminée depuis $FICHIER"
