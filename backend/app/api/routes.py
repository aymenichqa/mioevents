from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select

from app.core import config
from app.db.database import Comment, Session
from app.services import youtube

router = APIRouter()


def check_key(x_api_key: str = Header(default="")):
    if not config.APP_API_KEY or x_api_key != config.APP_API_KEY:
        raise HTTPException(401, "Clé API manquante ou incorrecte")


class ImportRequest(BaseModel):
    url: str


@router.post("/imports", dependencies=[Depends(check_key)])
def import_video(body: ImportRequest):
    try:
        video_id = youtube.extract_video_id(body.url)
        comments = youtube.fetch_comments(video_id, config.YOUTUBE_API_KEY)
    except ValueError as error:
        raise HTTPException(422, str(error))
    except httpx.HTTPError:
        raise HTTPException(502, "Échec de l'appel à YouTube")
    with Session.begin() as session:
        limit = datetime.now(timezone.utc) - timedelta(days=30)
        session.execute(delete(Comment).where(Comment.fetched_at < limit))
        for comment in comments:
            session.merge(Comment(**comment, fetched_at=datetime.now(timezone.utc)))
    return {"video_id": video_id, "imported": len(comments)}


@router.get("/videos/{video_id}/comments", dependencies=[Depends(check_key)])
def list_comments(video_id: str):
    with Session() as session:
        rows = session.scalars(select(Comment).where(Comment.video_id == video_id)).all()
        return [{"text": r.text, "published_at": r.published_at} for r in rows]
