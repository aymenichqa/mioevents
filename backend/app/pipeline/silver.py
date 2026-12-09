"""Couche silver : textes nettoyés, dédoublonnés et étiquetés par langue, en Parquet."""

from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from app.core import config
from app.services.language import detect_language
from app.services.text import clean_text

SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("video_id", pa.string()),
        ("event_id", pa.string()),
        ("texte", pa.string()),
        ("published_at", pa.string()),
        ("langue", pa.string()),
        ("origine", pa.string()),
        ("collecte", pa.string()),
    ]
)


def silver_path(event_id: str, video_id: str) -> Path:
    """Chemin du fichier silver d'une vidéo."""
    return Path(config.DATA_DIR) / "silver" / event_id / f"{video_id}.parquet"


def rows_from_comments(
    comments: list[dict],
    event_id: str,
    video_id: str,
    origine: str = "youtube",
    day: date | None = None,
) -> list[dict]:
    """Nettoie les commentaires, détecte la langue et prépare les lignes silver."""
    collecte = (day or date.today()).isoformat()
    return [
        {
            "id": comment["id"],
            "video_id": video_id,
            "event_id": event_id,
            "texte": clean_text(comment["texte"]),
            "published_at": comment["published_at"],
            "langue": detect_language(comment["texte"]),
            "origine": origine,
            "collecte": collecte,
        }
        for comment in comments
    ]


def read_rows(path: Path) -> list[dict]:
    """Lit les lignes d'un fichier Parquet, ou renvoie une liste vide."""
    if not path.exists():
        return []
    return pq.read_table(path).to_pylist()


def write_silver(event_id: str, video_id: str, rows: list[dict]) -> Path:
    """Fusionne des lignes avec le fichier silver, sans doublon d'identifiant."""
    path = silver_path(event_id, video_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = {row["id"]: row for row in read_rows(path)}
    merged.update({row["id"]: row for row in rows})
    pq.write_table(pa.Table.from_pylist(list(merged.values()), schema=SCHEMA), path)
    return path
