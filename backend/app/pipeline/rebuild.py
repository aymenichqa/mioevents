"""Reconstruit la base depuis data/silver, avec les étiquettes de data/gold si elles existent."""

import argparse
import re
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import delete

from app.core import config
from app.db.database import Comment, Event, Session, Video, database_name, init_db, is_test_database
from app.pipeline import gold, silver
from app.services.spam import mark_repetitive

EVENT_ID_RE = re.compile(r"^(?P<competition>.+)-(?P<date>\d{4}-\d{2}-\d{2})-(?P<reste>.+)$")
LANGUES = ("fr", "en", "ar")


def event_from_id(event_id: str) -> dict:
    """Devine les métadonnées d'un événement à partir de son identifiant."""
    match = EVENT_ID_RE.match(event_id)
    if not match:
        return {"nom": event_id, "competition": "", "date": date.today(), "suivi": False}
    return {
        "nom": match.group("reste").replace("-", " "),
        "competition": match.group("competition").replace("-", " "),
        "date": date.fromisoformat(match.group("date")),
        "suivi": False,
    }


def silver_events() -> list[str]:
    """Liste les événements présents dans data/silver."""
    root = Path(config.DATA_DIR) / "silver"
    return sorted(path.name for path in root.glob("*") if path.is_dir())


def read_silver_event(event_id: str) -> list[dict]:
    """Lit toutes les lignes silver d'un événement."""
    rows = []
    for path in sorted((Path(config.DATA_DIR) / "silver" / event_id).glob("*.parquet")):
        rows.extend(silver.read_rows(path))
    return rows


def rebuild_event(session, event_id: str, vider: bool = False) -> dict:
    """Recrée un événement, ses vidéos et ses commentaires depuis le silver."""
    rows = read_silver_event(event_id)
    meta = gold.read_meta(event_id) or event_from_id(event_id)
    event_date = meta.get("date")
    if isinstance(event_date, str):
        event_date = date.fromisoformat(event_date)
    if vider:
        video_ids = [video.id for video in session.query(Video).filter_by(event_id=event_id)]
        if video_ids:
            session.execute(delete(Comment).where(Comment.video_id.in_(video_ids)))
    session.merge(
        Event(
            id=event_id,
            nom=meta.get("nom", event_id),
            competition=meta.get("competition", ""),
            date=event_date or date.today(),
            suivi=meta.get("suivi", False),
        )
    )
    videos = {item["id"]: item for item in meta.get("videos", [])}
    for row in rows:
        info = videos.get(row["video_id"], {})
        session.merge(
            Video(
                id=row["video_id"],
                event_id=event_id,
                titre=info.get("titre", "") or "",
                chaine=info.get("chaine", "") or "",
                source_type=info.get("source_type", "autre"),
                statut=info.get("statut", "importee"),
            )
        )
    for row in rows:
        session.merge(
            Comment(
                id=row["id"],
                video_id=row["video_id"],
                texte=row["texte"],
                published_at=datetime.fromisoformat(row["published_at"]),
                langue=row["langue"],
                origine=row.get("origine") or "youtube",
                fetched_at=silver.collecte_moment(row["collecte"]),
            )
        )
    session.flush()
    repetitifs = mark_repetitive(session, event_id=event_id)["repetitifs"]
    sentiments = 0
    for comment_id, values in gold.read_etiquettes(event_id).items():
        comment = session.get(Comment, comment_id)
        if not comment or comment.repetitif or comment.langue not in LANGUES:
            continue
        if values.get("sentiment"):
            comment.sentiment = values["sentiment"]
            comment.sentiment_score = values.get("sentiment_score")
            comment.theme = values.get("theme")
            sentiments += 1
    return {
        "evenement": event_id,
        "videos": len({row["video_id"] for row in rows}),
        "commentaires": len(rows),
        "sentiments": sentiments,
        "repetitifs": repetitifs,
    }


def rebuild(event_id: str | None = None, vider: bool = False) -> dict:
    """Reconstruit un événement, ou tous ceux du silver, et donne les totaux."""
    if vider and not event_id:
        raise SystemExit("refus : --vider exige --evenement")
    event_ids = [event_id] if event_id else silver_events()
    totaux = {
        "evenements": len(event_ids),
        "videos": 0,
        "commentaires": 0,
        "sentiments": 0,
        "repetitifs": 0,
    }
    with Session.begin() as session:
        for one_id in event_ids:
            result = rebuild_event(session, one_id, vider=vider)
            for key in ("videos", "commentaires", "sentiments", "repetitifs"):
                totaux[key] += result[key]
    return totaux


def main() -> None:
    """Commande dédiée : python -m app.pipeline.rebuild [--evenement <id>] [--vider]."""
    parser = argparse.ArgumentParser(description="Reconstruit la base depuis le silver.")
    parser.add_argument("--evenement", help="identifiant de l'événement, sinon tous")
    parser.add_argument(
        "--vider",
        action="store_true",
        help="supprime d'abord les commentaires de l'événement (exige --evenement)",
    )
    parser.add_argument(
        "--autoriser-base-reelle",
        action="store_true",
        help="autorise --vider sur une base dont le nom ne contient pas « test »",
    )
    args = parser.parse_args()
    print(f"base : {database_name()}")
    if args.vider:
        if not args.evenement:
            raise SystemExit("refus : --vider exige --evenement")
        if not is_test_database(config.DATABASE_URL) and not args.autoriser_base_reelle:
            raise SystemExit(
                "refus : --vider sur une base réelle ; "
                "ajouter --autoriser-base-reelle après une sauvegarde"
            )
    init_db()
    print(rebuild(args.evenement, vider=args.vider))


if __name__ == "__main__":
    main()
