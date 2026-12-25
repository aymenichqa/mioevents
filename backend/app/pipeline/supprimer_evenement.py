"""Commande de suppression d'un match, la même que le bouton de la page Événements.

Par défaut, seul un match vide est supprimé. ``--tout`` efface aussi ses vidéos,
ses commentaires, leurs annotations, son bronze, son silver et son gold. La
commande affiche le nom de la base avant d'écrire. Sur une base dont le nom ne
contient pas « test », il faut ajouter ``--autoriser-base-reelle``, et seulement
après une sauvegarde.

    python -m app.pipeline.supprimer_evenement --evenement <id> [--tout]
"""

import argparse

from app.core import config
from app.db.database import Session, database_name, init_db, is_test_database
from app.pipeline.gestion import Refus, supprimer


def main() -> None:
    """Commande protégée : python -m app.pipeline.supprimer_evenement --evenement <id>."""
    parser = argparse.ArgumentParser(description="Supprime un match.")
    parser.add_argument("--evenement", required=True, help="identifiant du match")
    parser.add_argument(
        "--tout",
        action="store_true",
        help="efface aussi les vidéos, les commentaires et les résultats du match",
    )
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
    try:
        with Session() as session:
            result = supprimer(session, args.evenement, tout=args.tout)
    except (Refus, LookupError) as error:
        raise SystemExit(f"refus : {error}")
    print(
        f"supprimé : {result['evenement']} ({result['nom']}) — "
        f"{result['videos']} vidéo(s), {result['commentaires']} commentaire(s)"
    )


if __name__ == "__main__":
    main()
