"""Commande unique du pipeline : collecte, couches, analyses et export d'un événement.

Chaque étape affiche ce qu'elle lit, ce qu'elle écrit, le nombre de lignes et sa
durée. Toutes les écritures se font par identifiant : relancer une étape ne crée
pas de doublon. La commande ne supprime rien et ne touche qu'un seul événement.
"""

import argparse
import time
from datetime import date, datetime
from pathlib import Path

import httpx

from app.core import config
from app.db.database import Comment, Event, Session, Video, init_db
from app.pipeline import bronze, export, silver
from app.services import sentiment, spam, themes, youtube
from app.services.language import detect_language

ETAPES = (
    "import",
    "bronze",
    "silver",
    "langue",
    "repetition",
    "ton",
    "incertitude",
    "themes",
    "export",
)
LANGUES = ("fr", "en", "ar")


def choisir_etapes(texte: str | None) -> list[str]:
    """Renvoie les étapes demandées dans l'ordre du pipeline, ou toutes."""
    if not texte:
        return list(ETAPES)
    demandees = [nom.strip() for nom in texte.split(",") if nom.strip()]
    inconnues = [nom for nom in demandees if nom not in ETAPES]
    if inconnues:
        raise ValueError("étape inconnue : " + ", ".join(inconnues))
    return [nom for nom in ETAPES if nom in demandees]


def videos_of(session, event_id: str) -> list[Video]:
    """Liste les vidéos d'un événement, triées par identifiant."""
    return session.query(Video).filter_by(event_id=event_id).order_by(Video.id).all()


def etape_import(session, event_id: str) -> dict:
    """Lit l'API YouTube et écrit le bronze du jour, en remplaçant l'ancien."""
    if not config.YOUTUBE_API_KEY:
        raise SystemExit("YOUTUBE_API_KEY absente : l'étape import ne peut pas lire YouTube")
    day = date.today()
    videos = videos_of(session, event_id)
    pages = 0
    comments = 0
    files = 0
    for video in videos:
        try:
            pages_of_video = youtube.fetch_pages(video.id, config.YOUTUBE_API_KEY)
        except youtube.CommentsDisabled:
            video.statut = "indisponible"
            continue
        except httpx.HTTPError as error:
            video.statut = "erreur"
            print(f"  vidéo {video.id} : erreur {error}")
            continue
        bronze.write_bronze(event_id, video.id, pages_of_video, day, ecraser=True)
        pages += len(pages_of_video)
        comments += len(youtube.comments_from_pages(pages_of_video, video.id))
        video.statut = "importee"
        files += 1
    return {
        "lit": f"vidéos en base ({len(videos)}) et API YouTube",
        "ecrit": f"data/bronze/{event_id} ({files} fichiers)",
        "lignes": f"{pages} pages, {comments} commentaires",
    }


def etape_bronze(session, event_id: str) -> dict:
    """Relit le bronze et contrôle les pages, les commentaires et les doublons."""
    pages = 0
    comments = 0
    seen = set()
    doublons = 0
    for video in videos_of(session, event_id):
        for page in bronze.read_pages(event_id, video.id):
            pages += 1
            for comment in youtube.comments_from_pages([page], video.id):
                comments += 1
                if comment["id"] in seen:
                    doublons += 1
                seen.add(comment["id"])
    return {
        "lit": f"data/bronze/{event_id}",
        "ecrit": "rien",
        "lignes": f"{pages} pages, {comments} commentaires, {doublons} doublons",
    }


def etape_silver(session, event_id: str) -> dict:
    """Nettoie le bronze et fusionne les lignes dans le silver, sans doublon."""
    total = 0
    files = 0
    for video in videos_of(session, event_id):
        comments = youtube.comments_from_pages(
            bronze.read_pages(event_id, video.id), video.id
        )
        if not comments:
            continue
        rows = silver.rows_from_comments(comments, event_id, video.id)
        silver.write_silver(event_id, video.id, rows)
        for row in rows:
            session.merge(
                Comment(
                    id=row["id"],
                    video_id=video.id,
                    texte=row["texte"],
                    published_at=datetime.fromisoformat(row["published_at"]),
                    langue=row["langue"],
                    origine=row["origine"],
                )
            )
        total += len(rows)
        files += 1
    session.flush()
    return {
        "lit": f"data/bronze/{event_id}",
        "ecrit": f"data/silver/{event_id} ({files} fichiers)",
        "lignes": f"{total} commentaires",
    }


def etape_langue(session, event_id: str) -> dict:
    """Recalcule la langue dans le silver et en base, à partir du texte."""
    lignes = 0
    for path in sorted((Path(config.DATA_DIR) / "silver" / event_id).glob("*.parquet")):
        rows = silver.read_rows(path)
        if not rows:
            continue
        for row in rows:
            row["langue"] = detect_language(row["texte"])
        silver.write_silver(event_id, path.stem, rows)
        lignes += len(rows)
    query = session.query(Comment).join(Comment.video).filter_by(event_id=event_id)
    rows = query.all()
    for row in rows:
        row.langue = detect_language(row.texte)
    return {
        "lit": "textes silver et commentaires en base",
        "ecrit": "langue dans le silver et en base",
        "lignes": f"{lignes} lignes silver, {len(rows)} commentaires",
    }


def etape_repetition(session, event_id: str) -> dict:
    """Marque les commentaires répétitifs, vidéo par vidéo."""
    result = spam.mark_repetitive(session, event_id=event_id)
    return {
        "lit": f"commentaires en base ({result['commentaires']})",
        "ecrit": "colonne repetitif",
        "lignes": f"{result['repetitifs']} répétitifs (seuil {result['seuil']})",
    }


def etape_ton(session, event_id: str) -> dict:
    """Étiquette le ton des commentaires fr, en et ar qui n'ont pas encore de ton."""
    result = sentiment.label_comments(session, event_id=event_id)
    return {
        "lit": "commentaires fr, en et ar non répétitifs",
        "ecrit": "sentiment et score",
        "lignes": f"{result['commentaires_etiquetes']} étiquetés, {result['sentiment_vide']} vidés",
    }


def etape_incertitude(session, event_id: str) -> dict:
    """Compte les commentaires dont le score est sous le seuil de confiance."""
    rows = session.query(Comment).join(Comment.video).filter_by(event_id=event_id).all()
    analyses = 0
    surs = 0
    incertains = 0
    for row in rows:
        if row.repetitif or row.langue not in LANGUES or row.sentiment is None:
            continue
        analyses += 1
        if row.sentiment_score is not None and row.sentiment_score < config.SEUIL_CONFIANCE:
            incertains += 1
        else:
            surs += 1
    return {
        "lit": "sentiment et score en base",
        "ecrit": "rien",
        "lignes": (
            f"{analyses} analysés, {surs} sûrs, {incertains} incertains "
            f"(seuil {config.SEUIL_CONFIANCE})"
        ),
    }


def etape_themes(session, event_id: str) -> dict:
    """Classe par thème les commentaires analysés qui n'ont pas encore de thème."""
    result = themes.assign(session, event_id=event_id)
    return {
        "lit": "commentaires analysés en base",
        "ecrit": "colonne theme",
        "lignes": f"{result['commentaires_themes']} classés",
    }


def etape_export(session, event_id: str) -> dict:
    """Écrit le gold de l'événement : métadonnées, vidéos et ton par commentaire."""
    path = export.export_event(session, event_id)
    return {
        "lit": f"base de l'événement {event_id}",
        "ecrit": str(path),
        "lignes": "1 fichier",
    }


FONCTIONS = {
    "import": etape_import,
    "bronze": etape_bronze,
    "silver": etape_silver,
    "langue": etape_langue,
    "repetition": etape_repetition,
    "ton": etape_ton,
    "incertitude": etape_incertitude,
    "themes": etape_themes,
    "export": etape_export,
}


def run(event_id: str, etapes: list[str]) -> None:
    """Lance les étapes demandées, une par une, et affiche le détail de chacune."""
    init_db()
    with Session() as session:
        if not session.get(Event, event_id):
            raise SystemExit(f"événement inconnu : {event_id}")
    total = len(etapes)
    for numero, nom in enumerate(etapes, 1):
        debut = time.perf_counter()
        with Session.begin() as session:
            resultat = FONCTIONS[nom](session, event_id)
        duree = time.perf_counter() - debut
        print(f"[{numero}/{total}] {nom} : {duree:.1f} s")
        print(f"  lit : {resultat['lit']}")
        print(f"  écrit : {resultat['ecrit']}")
        print(f"  lignes : {resultat['lignes']}")


def main() -> None:
    """Commande unique : python -m app.pipeline.run --evenement <id> [--etapes ...]."""
    parser = argparse.ArgumentParser(description="Enchaîne les étapes du pipeline.")
    parser.add_argument("--evenement", required=True, help="identifiant de l'événement")
    parser.add_argument(
        "--etapes",
        help="étapes séparées par des virgules, par exemple import,silver,ton",
    )
    args = parser.parse_args()
    try:
        etapes = choisir_etapes(args.etapes)
    except ValueError as error:
        parser.error(str(error))
    run(args.evenement, etapes)


if __name__ == "__main__":
    main()
