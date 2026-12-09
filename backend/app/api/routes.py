"""Routes de l'API : événements, vidéos, import et commentaires."""

import re
import unicodedata
from datetime import date, datetime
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


@router.get("/videos/{video_id}/comments", dependencies=[Depends(check_key)])
def list_comments(video_id: str):
    """Liste les commentaires stockés d'une vidéo."""
    with Session() as session:
        rows = session.scalars(
            select(Comment).where(Comment.video_id == video_id)
        ).all()
        return [
            {
                "id": row.id,
                "texte": row.texte,
                "published_at": row.published_at,
                "langue": row.langue,
                "sentiment": row.sentiment,
                "theme": row.theme,
                "origine": row.origine,
            }
            for row in rows
        ]
