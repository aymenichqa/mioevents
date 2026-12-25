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


def read_dated_pages(event_id: str, video_id: str) -> list[tuple[date, dict]]:
    """Lit les pages bronze d'une vidéo avec le jour de leur collecte.

    Le jour vient du nom du fichier (``AAAA-MM-JJ.jsonl``) : c'est la date à
    laquelle YouTube a été lu, donc celle qui compte pour la conservation. Les
    pages vont du plus ancien jour au plus récent. Un fichier mal nommé est une
    erreur : il ne doit pas rester dans la couche bronze.
    """
    pages = []
    root = Path(config.DATA_DIR) / "bronze" / event_id / video_id
    for path in sorted(root.glob("*.jsonl")):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError as error:
            raise ValueError(f"fichier bronze mal nommé : {path}") from error
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    pages.append((day, json.loads(line)))
    return pages


def read_pages(event_id: str, video_id: str) -> list[dict]:
    """Lit toutes les pages bronze d'une vidéo, du plus ancien au plus récent."""
    return [page for _, page in read_dated_pages(event_id, video_id)]
