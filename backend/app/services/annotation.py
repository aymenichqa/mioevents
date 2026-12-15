"""Tirage d'un échantillon de commentaires analysés, à annoter par deux personnes."""

import argparse
import csv
import random
from pathlib import Path

from app.core import config
from app.db.database import Comment, Session, init_db

TAILLE = {"fr": 60, "en": 60, "ar": 60}
GRAINE = 2026


def sample_rows(session, langue: str, nombre: int, event_id: str | None = None) -> list:
    """Prend au hasard des commentaires analysés d'une langue, sans répétitifs."""
    query = (
        session.query(Comment)
        .filter(Comment.langue == langue)
        .filter(Comment.repetitif.is_(False))
        .filter(Comment.sentiment.isnot(None))
        .order_by(Comment.id)
    )
    if event_id:
        query = query.join(Comment.video).filter_by(event_id=event_id)
    rows = query.all()
    if len(rows) <= nombre:
        return rows
    return random.Random(f"{GRAINE}-{langue}").sample(rows, nombre)


def write_sample(path: Path, rows: list) -> Path:
    """Écrit l'échantillon en CSV, avec quatre colonnes d'annotation vides.

    Le fichier ne contient aucune prédiction du modèle : ni ton, ni score. Les
    colonnes ``ironie`` et ``doute`` notent les cas que deux annotateurs doivent
    discuter.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "texte", "annotateur_1", "annotateur_2", "ironie", "doute"])
        for row in rows:
            writer.writerow([row.id, row.texte, "", "", "", ""])
    return path


def build_sample(event_id: str | None = None) -> tuple[Path, int]:
    """Construit data/annotation/echantillon.csv et renvoie son chemin et son nombre de lignes."""
    with Session() as session:
        rows = []
        for langue, nombre in TAILLE.items():
            rows.extend(sample_rows(session, langue, nombre, event_id))
        path = write_sample(Path(config.DATA_DIR) / "annotation" / "echantillon.csv", rows)
    return path, len(rows)


def main() -> None:
    """Commande dédiée : python -m app.services.annotation --evenement <id>."""
    parser = argparse.ArgumentParser(description="Tire un échantillon à annoter.")
    parser.add_argument("--evenement", help="identifiant de l'événement")
    args = parser.parse_args()
    init_db()
    path, count = build_sample(args.evenement)
    print({"fichier": str(path), "lignes": count})


if __name__ == "__main__":
    main()
