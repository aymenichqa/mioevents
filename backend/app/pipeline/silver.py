"""Couche silver : textes nettoyés, dédoublonnés et étiquetés par langue, en Parquet."""

from datetime import date, datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from app.core import config
from app.pipeline import bronze
from app.services import youtube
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
    """Nettoie les commentaires, détecte la langue et prépare les lignes silver.

    Un commentaire vide après nettoyage (un lien seul, par exemple) n'a rien à
    analyser : il n'entre pas dans le silver.
    """
    collecte = (day or date.today()).isoformat()
    rows = []
    for comment in comments:
        texte = clean_text(comment["texte"])
        if not texte:
            continue
        rows.append(
            {
                "id": comment["id"],
                "video_id": video_id,
                "event_id": event_id,
                "texte": texte,
                "published_at": comment["published_at"],
                "langue": detect_language(texte),
                "origine": origine,
                "collecte": collecte,
            }
        )
    return rows


def rows_from_bronze(
    event_id: str, video_id: str, origine: str = "youtube"
) -> tuple[list[dict], int]:
    """Construit toutes les lignes silver d'une vidéo à partir de son bronze.

    Chaque commentaire garde la version et la date de collecte du jour le plus
    récent où il apparaît dans le bronze : c'est sa dernière lecture sur YouTube.
    Renvoie les lignes et le nombre de commentaires écartés parce que vides.
    """
    derniers: dict[str, tuple[date, dict]] = {}
    for day, page in bronze.read_dated_pages(event_id, video_id):
        for comment in youtube.comments_from_pages([page], video_id):
            derniers[comment["id"]] = (day, comment)
    rows = []
    for day, comment in derniers.values():
        rows.extend(rows_from_comments([comment], event_id, video_id, origine, day))
    return rows, len(derniers) - len(rows)


def collecte_moment(collecte: str) -> datetime:
    """Donne le début du jour de collecte, en UTC : la date utilisée par la purge."""
    return datetime.combine(date.fromisoformat(collecte), datetime.min.time(), tzinfo=timezone.utc)


def read_rows(path: Path) -> list[dict]:
    """Lit les lignes d'un fichier Parquet, ou renvoie une liste vide."""
    if not path.exists():
        return []
    return pq.read_table(path).to_pylist()


def replace_silver(path: Path, rows: list[dict]) -> Path:
    """Remplace tout le contenu d'un fichier silver par ces lignes, sans fusion."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), path)
    return path


def write_silver(event_id: str, video_id: str, rows: list[dict]) -> Path:
    """Fusionne des lignes avec le fichier silver, sans doublon d'identifiant."""
    path = silver_path(event_id, video_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = {row["id"]: row for row in read_rows(path)}
    merged.update({row["id"]: row for row in rows})
    pq.write_table(pa.Table.from_pylist(list(merged.values()), schema=SCHEMA), path)
    return path
