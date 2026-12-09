"""Repérage des commentaires répétitifs : même texte normalisé au moins 5 fois par vidéo."""

import argparse
import re
from collections import Counter

from app.core import config
from app.db.database import Comment, Session, init_db

PONCTUATION_RE = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    """Met un texte en forme pour la comparaison : minuscules, sans ponctuation."""
    lowered = (text or "").casefold()
    without = PONCTUATION_RE.sub(" ", lowered)
    return " ".join(without.split())


def mark_video(session, video_id: str) -> int:
    """Marque les commentaires répétitifs d'une vidéo et renvoie leur nombre."""
    rows = session.query(Comment).filter(Comment.video_id == video_id).all()
    counts = Counter(normalize(row.texte) for row in rows)
    marked = 0
    for row in rows:
        key = normalize(row.texte)
        repetitive = bool(key) and counts[key] >= config.REPETITION_MIN
        row.repetitif = repetitive
        if repetitive:
            marked += 1
    return marked


def mark_repetitive(
    session, event_id: str | None = None, video_id: str | None = None
) -> dict:
    """Marque les commentaires répétitifs, vidéo par vidéo, et donne les totaux."""
    query = session.query(Comment)
    if video_id:
        query = query.filter(Comment.video_id == video_id)
    if event_id:
        query = query.join(Comment.video).filter_by(event_id=event_id)
    video_ids = sorted({row.video_id for row in query.all()})
    marked = sum(mark_video(session, one_id) for one_id in video_ids)
    total = query.count()
    return {"commentaires": total, "repetitifs": marked, "seuil": config.REPETITION_MIN}


def main() -> None:
    """Commande dédiée : python -m app.services.spam --evenement <id>."""
    parser = argparse.ArgumentParser(description="Marque les commentaires répétitifs.")
    parser.add_argument("--evenement", help="identifiant de l'événement")
    parser.add_argument("--video", help="identifiant de la vidéo")
    args = parser.parse_args()
    init_db()
    with Session.begin() as session:
        result = mark_repetitive(session, event_id=args.evenement, video_id=args.video)
    print(result)


if __name__ == "__main__":
    main()
