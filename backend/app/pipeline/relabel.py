"""Relance la détection de langue sur les fichiers silver et la base, sans réimporter."""

import argparse
from pathlib import Path

from app.core import config
from app.db.database import Comment, Session, init_db
from app.pipeline import silver
from app.services.language import detect_language


def silver_paths(event_id: str | None = None) -> list[Path]:
    """Liste les fichiers silver d'un événement, ou de tous les événements."""
    root = Path(config.DATA_DIR) / "silver"
    pattern = f"{event_id}/*.parquet" if event_id else "*/*.parquet"
    return sorted(root.glob(pattern))


def relabel_silver(event_id: str | None = None) -> int:
    """Recalcule la langue dans les fichiers silver et renvoie le nombre de lignes."""
    total = 0
    for path in silver_paths(event_id):
        rows = silver.read_rows(path)
        if not rows:
            continue
        for row in rows:
            row["langue"] = detect_language(row["texte"])
        silver.write_silver(rows[0]["event_id"], rows[0]["video_id"], rows)
        total += len(rows)
    return total


def relabel_database(event_id: str | None = None) -> int:
    """Recalcule la colonne langue en base et renvoie le nombre de commentaires."""
    with Session.begin() as session:
        query = session.query(Comment)
        if event_id:
            query = query.join(Comment.video).filter_by(event_id=event_id)
        rows = query.all()
        for row in rows:
            row.langue = detect_language(row.texte)
    return len(rows)


def count_languages(event_id: str | None = None) -> dict:
    """Compte les commentaires par langue, pour vérifier le résultat."""
    with Session() as session:
        query = session.query(Comment)
        if event_id:
            query = query.join(Comment.video).filter_by(event_id=event_id)
        counts: dict[str, int] = {}
        for row in query.all():
            name = row.langue or "inconnue"
            counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items()))


def main() -> None:
    """Commande dédiée : python -m app.pipeline.relabel --evenement <id>."""
    parser = argparse.ArgumentParser(description="Relance la détection de langue.")
    parser.add_argument("--evenement", help="identifiant de l'événement")
    args = parser.parse_args()
    init_db()
    rows = relabel_silver(args.evenement)
    comments = relabel_database(args.evenement)
    print(
        {
            "lignes_silver": rows,
            "commentaires": comments,
            "langues": count_languages(args.evenement),
        }
    )


if __name__ == "__main__":
    main()
