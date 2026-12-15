"""Couche bronze : réponses brutes de l'API, en JSONL, sans identité d'auteur."""

import json
from datetime import date
from pathlib import Path

from app.core import config

AUTHOR_KEYS = (
    "authorDisplayName",
    "authorProfileImageUrl",
    "authorChannelUrl",
    "authorChannelId",
)


def sanitize(value):
    """Copie une structure JSON en retirant tous les champs d'auteur."""
    if isinstance(value, dict):
        return {
            key: sanitize(item)
            for key, item in value.items()
            if key not in AUTHOR_KEYS
        }
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    return value


def bronze_path(event_id: str, video_id: str, day: date) -> Path:
    """Chemin du fichier bronze du jour pour un couple événement/vidéo."""
    return Path(config.DATA_DIR) / "bronze" / event_id / video_id / f"{day.isoformat()}.jsonl"


def write_bronze(
    event_id: str,
    video_id: str,
    pages: list[dict],
    day: date | None = None,
    ecraser: bool = False,
) -> Path:
    """Ajoute les pages brutes du jour au fichier bronze, sans auteur.

    Avec ``ecraser``, le fichier du jour est remplacé : relancer une collecte ne
    laisse pas deux copies des mêmes pages.
    """
    day = day or date.today()
    path = bronze_path(event_id, video_id, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w" if ecraser else "a", encoding="utf-8") as handle:
        for page in pages:
            handle.write(json.dumps(sanitize(page), ensure_ascii=False) + "\n")
    return path


def read_pages(event_id: str, video_id: str) -> list[dict]:
    """Lit toutes les pages bronze d'une vidéo, du plus ancien au plus récent."""
    pages = []
    root = Path(config.DATA_DIR) / "bronze" / event_id / video_id
    for path in sorted(root.glob("*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    pages.append(json.loads(line))
    return pages
