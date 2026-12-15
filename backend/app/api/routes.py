"""Routes de l'API : événements, vidéos, import, statistiques et tableau de bord."""

import re
import unicodedata
from datetime import date, datetime, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core import config
from app.db.database import Comment, Event, Session, Video
from app.pipeline import bronze, purge, silver
from app.services import entites, terms, themes, youtube

router = APIRouter()

SourceType = Literal["resume", "reactions", "conference", "rediffusion", "autre"]

# Les commentaires réels d'un match s'étalent sur une journée :
# une tranche d'une heure laisse chaque tranche remplie.
TRANCHE_DEFAUT = 60
PRIORITE_MAX = 5


def check_key(x_api_key: str = Header(default="")) -> None:
    """Refuse la requête si la clé d'accès d'en-tête ne correspond pas."""
    if not config.APP_API_KEY or x_api_key != config.APP_API_KEY:
        raise HTTPException(401, "Clé API manquante ou incorrecte")


def build_event_id(competition: str, day: date, equipe_a: str, equipe_b: str) -> str:
    """Construit l'identifiant competition-date-equipeA-equipeB."""
    raw = f"{competition}-{day.isoformat()}-{equipe_a}-{equipe_b}"
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


class EventIn(BaseModel):
    """Corps de POST /events."""

    nom: str
    competition: str
    date: date
    equipe_a: str
    equipe_b: str
    suivi: bool = False


class VideoIn(BaseModel):
    """Corps de POST /events/{id}/videos."""

    url: str
    source_type: SourceType = "autre"
    titre: str = ""
    chaine: str = ""


SENTIMENTS = ("positif", "neutre", "negatif")
LANGUES = ("fr", "en", "ar")


def empty_counts() -> dict:
    """Compteurs vides : total, analysés, sûrs, incertains, bruit et ton."""
    return {
        "total": 0,
        "analyses": 0,
        "surs": 0,
        "incertains": 0,
        "hors_perimetre": 0,
        "repetitifs": 0,
        "sentiment": {name: 0 for name in SENTIMENTS} | {"non_analyse": 0},
    }


def is_uncertain(score: float | None) -> bool:
    """Vrai si le score du modèle est sous le seuil de confiance."""
    return score is not None and score < config.SEUIL_CONFIANCE


def add_to_counts(counts: dict, row) -> None:
    """Ajoute un commentaire aux compteurs, à part s'il est répétitif ou hors langue.

    Un commentaire dont le score est sous le seuil de confiance est compté comme
    incertain : il ne donne aucun point au ton, donc il sort du baromètre et de la
    part de négatif.
    """
    counts["total"] += 1
    if row.repetitif:
        counts["repetitifs"] += 1
        return
    if row.langue not in LANGUES:
        counts["hors_perimetre"] += 1
        return
    if row.sentiment in SENTIMENTS:
        counts["analyses"] += 1
        if is_uncertain(row.sentiment_score):
            counts["incertains"] += 1
            return
        counts["surs"] += 1
        counts["sentiment"][row.sentiment] += 1
    else:
        counts["sentiment"]["non_analyse"] += 1


def count_rows(rows) -> dict:
    """Compte un ensemble de commentaires."""
    counts = empty_counts()
    for row in rows:
        add_to_counts(counts, row)
    return counts


def percent(part: int, total: int) -> float:
    """Donne un pourcentage arrondi à un dixième ; zéro si le total est nul."""
    return round(100 * part / total, 1) if total else 0.0


def moment_of(moment: datetime) -> datetime:
    """Ramène une date en UTC, même si la base la rend sans fuseau."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def floor_moment(moment: datetime, minutes: int) -> datetime:
    """Ramène une date au début de sa tranche de N minutes, en UTC."""
    moment = moment_of(moment)
    return moment.replace(minute=moment.minute - moment.minute % minutes, second=0, microsecond=0)


def sentiment_evolution(rows, minutes: int) -> list[dict]:
    """Groupe les commentaires par tranche de N minutes, tranches vides omises."""
    buckets: dict[datetime, dict] = {}
    for row in rows:
        start = floor_moment(row.published_at, minutes)
        bucket = buckets.setdefault(start, {"debut": start.isoformat(), **empty_counts()})
        add_to_counts(bucket, row)
    return [buckets[start] for start in sorted(buckets)]


def video_link(video_id: str, comment_id: str | None = None) -> str:
    """Construit le lien YouTube d'une vidéo, ou d'un commentaire précis."""
    link = f"https://www.youtube.com/watch?v={video_id}"
    if comment_id:
        link += f"&lc={comment_id}"
    return link


def event_to_dict(event: Event, videos: int) -> dict:
    """Sérialise un événement pour l'API."""
    return {
        "id": event.id,
        "nom": event.nom,
        "competition": event.competition,
        "date": event.date.isoformat(),
        "suivi": event.suivi,
        "videos": videos,
    }


def event_rows(session, event_id: str) -> tuple[list[Video], list[Comment]]:
    """Renvoie les vidéos et les commentaires d'un événement."""
    videos = session.scalars(
        select(Video).where(Video.event_id == event_id).order_by(Video.id)
    ).all()
    if not videos:
        return [], []
    rows = session.scalars(
        select(Comment)
        .where(Comment.video_id.in_([video.id for video in videos]))
        .order_by(Comment.published_at)
    ).all()
    return list(videos), list(rows)


def priority_rows(rows) -> list[dict]:
    """Choisit les commentaires négatifs les plus confiants, sans nom d'auteur."""
    negatifs = [
        row
        for row in rows
        if row.sentiment == "negatif"
        and not row.repetitif
        and row.langue in LANGUES
        and not is_uncertain(row.sentiment_score)
    ]
    negatifs.sort(
        key=lambda row: (
            row.sentiment_score if row.sentiment_score is not None else 0.0,
            moment_of(row.published_at).timestamp(),
        ),
        reverse=True,
    )
    return [
        {
            "id": row.id,
            "texte": row.texte,
            "published_at": moment_of(row.published_at).isoformat(),
            "langue": row.langue,
            "video_id": row.video_id,
            "score": round(100 * (row.sentiment_score or 0.0)),
            "lien": video_link(row.video_id, row.id),
        }
        for row in negatifs[:PRIORITE_MAX]
    ]


@router.post("/events", dependencies=[Depends(check_key)])
def create_event(body: EventIn):
    """Crée un événement et renvoie son identifiant."""
    event_id = build_event_id(body.competition, body.date, body.equipe_a, body.equipe_b)
    with Session.begin() as session:
        if session.get(Event, event_id):
            raise HTTPException(409, "Événement déjà présent")
        session.add(
            Event(
                id=event_id,
                nom=body.nom,
                competition=body.competition,
                date=body.date,
                suivi=body.suivi,
            )
        )
    return {
        "id": event_id,
        "nom": body.nom,
        "competition": body.competition,
        "date": body.date.isoformat(),
        "suivi": body.suivi,
        "videos": 0,
    }


@router.get("/events", dependencies=[Depends(check_key)])
def list_events():
    """Liste les événements avec le nombre de vidéos."""
    with Session() as session:
        counts = dict(
            session.execute(
                select(Video.event_id, func.count(Video.id)).group_by(Video.event_id)
            ).all()
        )
        events = session.scalars(select(Event).order_by(Event.date.desc())).all()
        return [event_to_dict(event, counts.get(event.id, 0)) for event in events]


@router.post("/events/{event_id}/videos", dependencies=[Depends(check_key)])
def add_video(event_id: str, body: VideoIn):
    """Ajoute une vidéo YouTube à un événement."""
    try:
        video_id = youtube.extract_video_id(body.url)
    except ValueError as error:
        raise HTTPException(422, str(error))
    titre, chaine = body.titre, body.chaine
    with Session.begin() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "Événement inconnu")
    if (not titre or not chaine) and config.YOUTUBE_API_KEY:
        try:
            info = youtube.get_video_info(video_id, config.YOUTUBE_API_KEY)
        except httpx.HTTPError:
            info = {}
        titre = titre or info.get("titre", "")
        chaine = chaine or info.get("chaine", "")
    with Session.begin() as session:
        video = session.get(Video, video_id)
        if video:
            video.event_id = event_id
            video.source_type = body.source_type
            video.titre = titre or video.titre
            video.chaine = chaine or video.chaine
            video.statut = "nouveau"
        else:
            session.add(
                Video(
                    id=video_id,
                    event_id=event_id,
                    titre=titre,
                    chaine=chaine,
                    source_type=body.source_type,
                    statut="nouveau",
                )
            )
    return {
        "id": video_id,
        "event_id": event_id,
        "source_type": body.source_type,
        "titre": titre,
        "chaine": chaine,
    }


@router.post("/events/{event_id}/import", dependencies=[Depends(check_key)])
def import_event(event_id: str):
    """Importe les commentaires des vidéos d'un événement, sans bloquer sur une erreur."""
    day = date.today()
    result = []
    with Session.begin() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "Événement inconnu")
        videos = session.scalars(select(Video).where(Video.event_id == event_id)).all()
        for video in videos:
            try:
                pages = youtube.fetch_pages(video.id, config.YOUTUBE_API_KEY)
            except youtube.CommentsDisabled:
                video.statut = "indisponible"
                result.append({"video_id": video.id, "statut": "indisponible"})
                continue
            except httpx.HTTPError as error:
                video.statut = "erreur"
                result.append(
                    {"video_id": video.id, "statut": "erreur", "detail": str(error)}
                )
                continue
            bronze.write_bronze(event_id, video.id, pages, day)
            comments = youtube.comments_from_pages(pages, video.id)
            rows = silver.rows_from_comments(comments, event_id, video.id, day=day)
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
            video.statut = "importee"
            result.append(
                {"video_id": video.id, "statut": "importee", "commentaires": len(rows)}
            )
        purge.purge_all(session)
    return {"evenement": event_id, "videos": result}


@router.get("/events/{event_id}/stats", dependencies=[Depends(check_key)])
def event_stats(event_id: str, tranche: int = TRANCHE_DEFAUT):
    """Donne le ton global, par vidéo et par tranche de N minutes."""
    if tranche < 1 or tranche > 1440:
        raise HTTPException(422, "Tranche attendue entre 1 et 1440 minutes")
    with Session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise HTTPException(404, "Événement inconnu")
        videos, rows = event_rows(session, event_id)
        by_video = []
        for video in videos:
            own = [row for row in rows if row.video_id == video.id]
            by_video.append(
                {
                    "video_id": video.id,
                    "titre": video.titre,
                    "chaine": video.chaine,
                    "source_type": video.source_type,
                    "statut": video.statut,
                    **count_rows(own),
                }
            )
        return {
            "evenement": event_to_dict(event, len(videos)),
            **count_rows(rows),
            "par_video": by_video,
            "tranche_minutes": tranche,
            "evolution": sentiment_evolution(rows, tranche),
        }


@router.get("/events/{event_id}/dashboard", dependencies=[Depends(check_key)])
def event_dashboard(event_id: str, tranche: int = TRANCHE_DEFAUT):
    """Donne tout ce qu'affiche le tableau de bord d'un événement, en un appel."""
    if tranche < 1 or tranche > 1440:
        raise HTTPException(422, "Tranche attendue entre 1 et 1440 minutes")
    with Session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise HTTPException(404, "Événement inconnu")
        videos, rows = event_rows(session, event_id)
        perimetre = count_rows(rows)
        analyses = perimetre["analyses"]
        surs = perimetre["surs"]
        positif = perimetre["sentiment"]["positif"]
        negatif = perimetre["sentiment"]["negatif"]
        by_video = []
        for video in videos:
            own = [row for row in rows if row.video_id == video.id]
            counts = count_rows(own)
            by_video.append(
                {
                    "video_id": video.id,
                    "titre": video.titre,
                    "chaine": video.chaine,
                    "source_type": video.source_type,
                    "statut": video.statut,
                    "lien": video_link(video.id),
                    **counts,
                }
            )
        actualise = max((moment_of(row.fetched_at) for row in rows), default=None)
        heures = [moment_of(row.published_at) for row in rows]
        return {
            "evenement": event_to_dict(event, len(videos)),
            "actualise_le": actualise.isoformat() if actualise else None,
            "premier_commentaire": min(heures).isoformat() if heures else None,
            "dernier_commentaire": max(heures).isoformat() if heures else None,
            "fuseau": config.FUSEAU,
            "seuil_confiance": config.SEUIL_CONFIANCE,
            "indicateurs": {
                "analyses": analyses,
                "surs": surs,
                "incertains": perimetre["incertains"],
                "barometre": percent(positif - negatif, surs),
                "part_negatif": percent(negatif, surs),
                "bruit": perimetre["repetitifs"] + perimetre["hors_perimetre"],
            },
            "perimetre": perimetre,
            "tranche_minutes": tranche,
            "evolution": sentiment_evolution(rows, tranche),
            "videos": by_video,
            "priorite": priority_rows(rows),
            "termes": terms.top_terms(rows, config.SEUIL_CONFIANCE),
            "entites": entites.top_entities(rows, config.SEUIL_CONFIANCE, event_id),
            "themes": themes.summary(rows, config.SEUIL_CONFIANCE),
        }


@router.get("/videos/{video_id}/comments", dependencies=[Depends(check_key)])
def list_comments(
    video_id: str,
    langue: str | None = None,
    sentiment: str | None = None,
    limite: int | None = None,
):
    """Liste les commentaires d'une vidéo, avec des filtres facultatifs."""
    if limite is not None and (limite < 1 or limite > 1000):
        raise HTTPException(422, "Limite attendue entre 1 et 1000")
    query = (
        select(Comment)
        .where(Comment.video_id == video_id)
        .order_by(Comment.published_at)
    )
    if langue:
        query = query.where(Comment.langue == langue)
    if sentiment:
        query = query.where(Comment.sentiment == sentiment)
    if limite:
        query = query.limit(limite)
    with Session() as session:
        rows = session.scalars(query).all()
        return [
            {
                "id": row.id,
                "texte": row.texte,
                "published_at": row.published_at,
                "langue": row.langue,
                "repetitif": row.repetitif,
                "sentiment": row.sentiment,
                "theme": row.theme,
                "origine": row.origine,
            }
            for row in rows
        ]
