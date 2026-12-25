"""Lecture des commentaires d'une vidéo par l'API YouTube Data v3."""

import re

import httpx

from app.core.config import MAX_PAGES

COMMENTS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"


class CommentsDisabled(Exception):
    """La vidéo refuse les commentaires : erreur 403 de raison « commentsDisabled »."""


class QuotaDepasse(Exception):
    """Le quota journalier de l'API est épuisé : inutile d'essayer d'autres vidéos."""


RAISONS_QUOTA = ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded")


def error_reason(response: httpx.Response) -> str:
    """Lit la raison d'une erreur de l'API YouTube, ou une chaîne vide."""
    try:
        return response.json()["error"]["errors"][0]["reason"]
    except (ValueError, KeyError, IndexError, TypeError):
        return ""


def extract_video_id(url: str) -> str:
    """Extrait l'identifiant à 11 caractères d'une URL YouTube."""
    match = re.search(r"(?:v=|youtu\.be/|shorts/|live/|embed/)([\w-]{11})", url)
    if not match:
        raise ValueError("URL YouTube invalide")
    return match.group(1)


def fetch_pages(video_id: str, api_key: str, max_pages: int = MAX_PAGES) -> list[dict]:
    """Lit les réponses brutes de commentThreads, page par page."""
    params = {
        "part": "snippet",
        "videoId": video_id,
        "maxResults": 100,
        "textFormat": "plainText",
        "order": "time",
    }
    pages = []
    for _ in range(max_pages):
        response = httpx.get(
            COMMENTS_URL,
            params=params,
            headers={"X-goog-api-key": api_key},
            timeout=20,
        )
        if response.status_code == 403:
            # Le même code 403 sert aux commentaires coupés, au quota et à une clé
            # refusée : seule la raison donnée par l'API permet de les distinguer.
            raison = error_reason(response)
            if raison == "commentsDisabled":
                raise CommentsDisabled(f"Commentaires désactivés pour la vidéo {video_id}")
            if raison in RAISONS_QUOTA:
                raise QuotaDepasse(f"Quota de l'API YouTube épuisé ({raison})")
        response.raise_for_status()
        data = response.json()
        pages.append(data)
        if "nextPageToken" not in data:
            break
        params["pageToken"] = data["nextPageToken"]
    return pages


def comments_from_pages(pages: list[dict], video_id: str) -> list[dict]:
    """Transforme les pages brutes en commentaires simples, sans auteur."""
    comments = []
    for page in pages:
        for item in page.get("items", []):
            top = item["snippet"]["topLevelComment"]
            comments.append(
                {
                    "id": top["id"],
                    "video_id": video_id,
                    "texte": top["snippet"]["textDisplay"],
                    "published_at": top["snippet"]["publishedAt"],
                }
            )
    return comments


def get_video_info(video_id: str, api_key: str) -> dict:
    """Lit le titre et la chaîne d'une vidéo avec videos.list, sans search.list."""
    response = httpx.get(
        VIDEOS_URL,
        params={"part": "snippet", "id": video_id},
        headers={"X-Goog-Api-Key": api_key},
        timeout=20,
    )
    response.raise_for_status()
    items = response.json().get("items", [])
    if not items:
        return {"titre": "", "chaine": ""}
    snippet = items[0]["snippet"]
    return {
        "titre": snippet.get("title", ""),
        "chaine": snippet.get("channelTitle", ""),
    }
