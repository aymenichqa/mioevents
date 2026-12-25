"""Supprime un événement vide, après contrôle de son contenu et de la base.

La commande sert à retirer une fiche créée par erreur. Elle refuse un événement
qui a des vidéos ou des commentaires : elle ne supprime jamais de données
collectées. Elle affiche le nom de la base avant d'écrire. Sur une base dont le
nom ne contient pas « test », il faut ajouter ``--autoriser-base-reelle``, et
seulement après une sauvegarde.

    python -m app.pipeline.supprimer_evenement --evenement <id>
"""

import argparse
import shutil

from app.core import config
from app.db.database import (
    Comment,
    Event,
    Session,
    Video,
    database_name,
    init_db,
    is_test_database,
)
from app.pipeline import gold


def contenu(session, event_id: str) -> tuple[int, int]:
    """Compte les vidéos et les commentaires d'un événement."""
    videos = session.query(Video).filter_by(event_id=event_id).count()
    comments = (
        session.query(Comment)
        .join(Video, Comment.video_id == Video.id)
        .filter(Video.event_id == event_id)
        .count()
    )
    return videos, comments


def supprimer(session, event_id: str) -> dict:
    """Supprime un événement vide ; refuse dès qu'il a une vidéo ou un commentaire."""
    event = session.get(Event, event_id)
    if event is None:
        raise SystemExit(f"événement inconnu : {event_id}")
    videos, comments = contenu(session, event_id)
    if videos or comments:
        raise SystemExit(
            f"refus : l'événement {event_id} a {videos} vidéo(s) "
            f"et {comments} commentaire(s)"
        )
    if gold.partitions(event_id):
        raise SystemExit(f"refus : l'événement {event_id} a des résultats dans le gold")
    nom = event.nom
    session.delete(event)
    # Sans partition, le dossier gold ne garde que la fiche de l'événement.
    if gold.event_dir(event_id).exists():
        shutil.rmtree(gold.event_dir(event_id))
    return {"evenement": event_id, "nom": nom, "videos": 0, "commentaires": 0}


def main() -> None:
    """Commande protégée : python -m app.pipeline.supprimer_evenement --evenement <id>."""
    parser = argparse.ArgumentParser(description="Supprime un événement vide.")
    parser.add_argument("--evenement", required=True, help="identifiant de l'événement")
    parser.add_argument(
        "--autoriser-base-reelle",
        action="store_true",
        help="autorise l'écriture sur une base dont le nom ne contient pas « test »",
    )
    args = parser.parse_args()
    print(f"base : {database_name()}")
    if not is_test_database(config.DATABASE_URL) and not args.autoriser_base_reelle:
        raise SystemExit(
            "refus : base réelle ; ajouter --autoriser-base-reelle après une sauvegarde"
        )
    init_db()
    with Session.begin() as session:
        result = supprimer(session, args.evenement)
    print(
        f"supprimé : {result['evenement']} ({result['nom']}) — "
        f"{result['videos']} vidéo(s), {result['commentaires']} commentaire(s)"
    )


if __name__ == "__main__":
    main()
