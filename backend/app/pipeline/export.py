"""Export des métadonnées et du sentiment dans data/gold, pour reconstruire la base."""

import argparse
import json
from pathlib import Path

from sqlalchemy import select

from app.core import config
from app.db.database import Comment, Event, Session, Video, init_db


def export_path(event_id: str) -> Path:
    """Chemin du fichier d'export d'un événement."""
    return Path(config.DATA_DIR) / "gold" / f"{event_id}.json"


def read_export(event_id: str) -> dict:
    """Lit l'export d'un événement, ou renvoie un dictionnaire vide."""
    path = export_path(event_id)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def export_event(session, event_id: str) -> Path:
    """Écrit l'export d'un événement : métadonnées et sentiment par commentaire."""
    event = session.get(Event, event_id)
    if not event:
        raise ValueError(f"Événement inconnu : {event_id}")
    videos = session.scalars(select(Video).where(Video.event_id == event_id)).all()
    rows = []
    if videos:
        rows = session.scalars(
            select(Comment).where(Comment.video_id.in_([video.id for video in videos]))
        ).all()
    payload = {
        "evenement": {
            "id": event.id,
            "nom": event.nom,
            "competition": event.competition,
            "date": event.date.isoformat(),
            "suivi": event.suivi,
        },
        "videos": [
            {
                "id": video.id,
                "titre": video.titre,
                "chaine": video.chaine,
                "source_type": video.source_type,
                "statut": video.statut,
            }
            for video in videos
        ],
        "commentaires": {
            row.id: {
                "sentiment": row.sentiment,
                "sentiment_score": row.sentiment_score,
                "theme": row.theme,
                "repetitif": row.repetitif,
            }
            for row in rows
        },
    }
    path = export_path(event_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def main() -> None:
    """Commande dédiée : python -m app.pipeline.export --evenement <id>."""
    parser = argparse.ArgumentParser(description="Exporte le gold d'un événement.")
    parser.add_argument("--evenement", required=True, help="identifiant de l'événement")
    args = parser.parse_args()
    init_db()
    with Session() as session:
        path = export_event(session, args.evenement)
    print({"fichier": str(path)})


if __name__ == "__main__":
    main()
