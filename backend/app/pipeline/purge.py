"""Purge des textes de plus de 30 jours, dans la base et dans les fichiers.

Avant de supprimer, la purge réécrit le gold de chaque événement : les agrégats
figés sont donc à jour. Dans le gold, elle ne retire que les étiquettes par
commentaire des partitions trop anciennes ; les agrégats restent.
"""

import argparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, select

from app.core import config
from app.db.database import (
    Annotation,
    Comment,
    Event,
    Session,
    database_name,
    init_db,
    is_test_database,
)
from app.pipeline import gold, silver


def cutoff(days: int | None = None) -> date:
    """Renvoie le premier jour conservé par la purge."""
    return date.today() - timedelta(days=config.PURGE_DAYS if days is None else days)


def purge_database(session, days: int | None = None) -> int:
    """Supprime de la base les commentaires collectés avant la limite.

    Les annotations de ces commentaires partent avec eux.
    """
    limit = datetime.combine(cutoff(days), datetime.min.time(), tzinfo=timezone.utc)
    anciens = select(Comment.id).where(Comment.fetched_at < limit)
    session.execute(delete(Annotation).where(Annotation.comment_id.in_(anciens)))
    result = session.execute(delete(Comment).where(Comment.fetched_at < limit))
    return result.rowcount or 0


def purge_bronze(days: int | None = None) -> list[str]:
    """Supprime les fichiers bronze dont la date est dépassée."""
    limit = cutoff(days)
    removed = []
    for path in (Path(config.DATA_DIR) / "bronze").glob("*/*/*.jsonl"):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if day < limit:
            path.unlink()
            removed.append(str(path))
    return removed


def purge_silver(days: int | None = None) -> list[str]:
    """Retire des fichiers silver les lignes collectées avant la limite.

    Le fichier est réécrit sans fusion, sinon les lignes anciennes reviendraient.
    Un fichier qui n'a plus aucune ligne est supprimé ; un fichier sans ligne
    ancienne n'est pas touché.
    """
    limit = cutoff(days).isoformat()
    changed = []
    for path in (Path(config.DATA_DIR) / "silver").glob("*/*.parquet"):
        rows = silver.read_rows(path)
        kept = [row for row in rows if row["collecte"] >= limit]
        if len(kept) == len(rows):
            continue
        if kept:
            silver.replace_silver(path, kept)
        else:
            path.unlink()
        changed.append(str(path))
    return changed


def purge_gold(days: int | None = None) -> list[str]:
    """Retire les étiquettes par commentaire des partitions gold dépassées.

    Les agrégats de la partition restent : elle est désormais figée.
    """
    limit = cutoff(days).isoformat()
    removed = []
    for path in etiquettes_files():
        jour = path.parent.name.removeprefix(gold.PREFIXE)
        if jour < limit:
            path.unlink()
            removed.append(str(path))
    return removed


def etiquettes_files() -> list[Path]:
    """Fichiers d'étiquettes de toutes les partitions gold."""
    return sorted(gold.gold_root().glob(f"*/{gold.PREFIXE}*/etiquettes.parquet"))


def refresh_gold(session) -> dict:
    """Réécrit le gold de chaque événement avant la purge, et note les refus."""
    refus = {}
    for event_id in session.scalars(select(Event.id)):
        try:
            gold.write_gold(session, event_id)
        except ValueError as error:
            refus[event_id] = str(error)
    return refus


def purge_all(session, days: int | None = None) -> dict:
    """Lance la purge complète et renvoie le détail."""
    refus = refresh_gold(session)
    return {
        "gold_non_actualise": refus,
        "commentaires": purge_database(session, days),
        "bronze": purge_bronze(days),
        "silver": purge_silver(days),
        "gold_etiquettes": purge_gold(days),
    }


def main() -> None:
    """Commande dédiée : python -m app.pipeline.purge [--autoriser-base-reelle]."""
    parser = argparse.ArgumentParser(description="Purge les textes de plus de 30 jours.")
    parser.add_argument(
        "--autoriser-base-reelle",
        action="store_true",
        help="autorise la purge sur une base dont le nom ne contient pas « test »",
    )
    args = parser.parse_args()
    print(f"base : {database_name()}")
    if not is_test_database(config.DATABASE_URL) and not args.autoriser_base_reelle:
        raise SystemExit(
            "refus : purge sur une base réelle ; "
            "ajouter --autoriser-base-reelle après une sauvegarde"
        )
    init_db()
    with Session.begin() as session:
        print(purge_all(session))


if __name__ == "__main__":
    main()
