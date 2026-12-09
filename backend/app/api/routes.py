"""Routes de l'API : événements, vidéos, import et commentaires."""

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
from app.services import youtube

router = APIRouter()

SourceType = Literal["resume", "reactions", "conference", "rediffusion", "autre"]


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


SENTIMENTS = ("positif", "neutre", "negatif")
LANGUES = ("fr", "en")


def empty_counts() -> dict:
    """Compteurs vides : total, analysés, hors périmètre, répétitifs et sentiment."""
    return {
        "total": 0,
        "analyses": 0,
        "hors_perimetre": 0,
        "repetitifs": 0,
        "sentiment": {name: 0 for name in SENTIMENTS} | {"non_analyse": 0},
    }


def add_to_counts(counts: dict, row) -> None:
    """Ajoute un commentaire aux compteurs, à part s'il est répétitif ou hors langue."""
    counts["total"] += 1
    if row.repetitif:
        counts["repetitifs"] += 1
        return
    if row.langue not in LANGUES:
        counts["hors_perimetre"] += 1
        return
    if row.sentiment in SENTIMENTS:
        counts["analyses"] += 1
        counts["sentiment"][row.sentiment] += 1
    else:
        counts["sentiment"]["non_analyse"] += 1


def count_rows(rows) -> dict:
    """Compte un ensemble de commentaires."""
    counts = empty_counts()
    for row in rows:
        add_to_counts(counts, row)
    return counts


def floor_moment(moment: datetime, minutes: int) -> datetime:
    """Ramène une date au début de sa tranche de N minutes, en UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    return moment.replace(minute=moment.minute - moment.minute % minutes, second=0, microsecond=0)


def sentiment_evolution(rows, minutes: int) -> list[dict]:
    """Groupe les commentaires par tranche de N minutes, tranches vides omises."""
    buckets: dict[datetime, dict] = {}
    for row in rows:
        start = floor_moment(row.published_at, minutes)
        bucket = buckets.setdefault(start, {"debut": start.isoformat(), **empty_counts()})
        add_to_counts(bucket, row)
    return [buckets[start] for start in sorted(buckets)]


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
    titre = body.titre
    with Session.begin() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "Événement inconnu")
    if not titre and config.YOUTUBE_API_KEY:
        try:
            titre = youtube.get_video_title(video_id, config.YOUTUBE_API_KEY)
        except httpx.HTTPError:
            titre = ""
    with Session.begin() as session:
        video = session.get(Video, video_id)
        if video:
            video.event_id = event_id
            video.source_type = body.source_type
            video.titre = titre or video.titre
            video.statut = "nouveau"
        else:
            session.add(
                Video(
                    id=video_id,
                    event_id=event_id,
                    titre=titre,
                    source_type=body.source_type,
                    statut="nouveau",
                )
            )
    return {
        "id": video_id,
        "event_id": event_id,
        "source_type": body.source_type,
        "titre": titre,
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
def event_stats(event_id: str, tranche: int = 10):
    """Donne le sentiment global, par vidéo et par tranche de N minutes."""
    if tranche < 1 or tranche > 1440:
        raise HTTPException(422, "Tranche attendue entre 1 et 1440 minutes")
    with Session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise HTTPException(404, "Événement inconnu")
        videos = session.scalars(
            select(Video).where(Video.event_id == event_id).order_by(Video.id)
        ).all()
        rows = []
        if videos:
            rows = session.scalars(
                select(Comment)
                .where(Comment.video_id.in_([video.id for video in videos]))
                .order_by(Comment.published_at)
            ).all()
        by_video = []
        for video in videos:
            own = [row for row in rows if row.video_id == video.id]
            by_video.append(
                {
                    "video_id": video.id,
                    "titre": video.titre,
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
