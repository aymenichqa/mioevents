"""Purge des textes de plus de 30 jours, dans la base et dans les fichiers."""

import argparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete

from app.core import config
from app.db.database import Comment, Session, database_name, init_db, is_test_database
from app.pipeline import silver


def cutoff(days: int | None = None) -> date:
    """Renvoie le premier jour conservé par la purge."""
    return date.today() - timedelta(days=days or config.PURGE_DAYS)


def purge_database(session, days: int | None = None) -> int:
    """Supprime de la base les commentaires collectés avant la limite."""
    limit = datetime.combine(cutoff(days), datetime.min.time(), tzinfo=timezone.utc)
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
    """Retire des fichiers silver les lignes collectées avant la limite."""
    limit = cutoff(days).isoformat()
    changed = []
    for path in (Path(config.DATA_DIR) / "silver").glob("*/*.parquet"):
        rows = [row for row in silver.read_rows(path) if row["collecte"] >= limit]
        if rows:
            silver.write_silver(path.parent.name, path.stem, rows)
        else:
            path.unlink()
        changed.append(str(path))
    return changed


def purge_all(session, days: int | None = None) -> dict:
    """Lance la purge complète et renvoie le détail."""
    return {
        "commentaires": purge_database(session, days),
        "bronze": purge_bronze(days),
        "silver": purge_silver(days),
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
