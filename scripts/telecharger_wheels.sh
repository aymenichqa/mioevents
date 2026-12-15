#!/usr/bin/env bash
# Télécharge toutes les dépendances Python pour Linux dans wheels/ et écrit leurs empreintes.
# Le téléchargement a lieu dans un conteneur python:3.12-slim, la même base que l'image backend.
set -euo pipefail

RACINE="$(cd "$(dirname "$0")/.." && pwd)"
DOSSIER="$RACINE/wheels"
REQUIREMENTS="$RACINE/backend/requirements.txt"
IMAGE="python:3.12-slim"
INDEX_TORCH="https://download.pytorch.org/whl/cpu"
INDEX_PYPI="https://pypi.org/simple"
ESSAIS=3

mkdir -p "$DOSSIER"

# Chemins Windows pour Docker Desktop, même lancé depuis Git Bash.
CHEMIN_ROUES="$(cd "$DOSSIER" && pwd -W 2>/dev/null || pwd)"
CHEMIN_REQUIREMENTS="$(cd "$(dirname "$REQUIREMENTS")" && pwd -W 2>/dev/null || dirname "$REQUIREMENTS")/requirements.txt"

telecharger() {
  local essai
  for essai in $(seq 1 "$ESSAIS"); do
    echo "téléchargement, essai $essai sur $ESSAIS"
    if MSYS2_ARG_CONV_EXCL='*' docker run --rm \
      -v "$CHEMIN_ROUES:/roues" \
      -v "$CHEMIN_REQUIREMENTS:/req/requirements.txt:ro" \
      "$IMAGE" \
      pip download -r /req/requirements.txt \
        --dest /roues \
        --index-url "$INDEX_TORCH" \
        --extra-index-url "$INDEX_PYPI" \
        --only-binary=:all: \
        --timeout 60 --retries 5; then
      return 0
    fi
    echo "échec, nouvel essai dans 15 s" >&2
    sleep 15
  done
  echo "échec après $ESSAIS essais : vérifier le réseau, puis relancer." >&2
  return 1
}

telecharger

cd "$DOSSIER"
if ! ls ./*.whl >/dev/null 2>&1; then
  echo "aucune roue téléchargée" >&2
  exit 1
fi

# Une roue « none-any » va sur toutes les plateformes. Une roue native doit viser
# Linux x86_64 : on refuse Windows, macOS, musl et ARM.
INCOMPATIBLES="$(ls ./*.whl | grep -E -- '(win_amd64|win32|macosx|musllinux|linux_aarch64|manylinux[^/]*aarch64)\.whl$' || true)"
if [ -n "$INCOMPATIBLES" ]; then
  echo "roues sans binaire pour Linux x86_64 :" >&2
  echo "$INCOMPATIBLES" >&2
  exit 1
fi

sha256sum ./*.whl > SHA256SUMS
sha256sum -c SHA256SUMS >/dev/null

if ! ls torch-*.whl | grep -q '+cpu'; then
  echo "attention : la roue torch n'est pas la version processeur (+cpu)" >&2
fi

echo "système : Linux x86_64 (python:3.12-slim)"
echo "roues : $(ls ./*.whl | wc -l), toutes compatibles Linux x86_64"
echo "taille : $(du -sh . | cut -f1)"
echo "empreintes : $DOSSIER/SHA256SUMS"
