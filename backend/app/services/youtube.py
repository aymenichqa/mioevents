import re

import httpx

URL = "https://www.googleapis.com/youtube/v3/commentThreads"


def extract_video_id(url: str) -> str:
    match = re.search(r"(?:v=|youtu\.be/|shorts/|live/)([\w-]{11})", url)
    if not match:
        raise ValueError("URL YouTube invalide")
    return match.group(1)


def fetch_comments(video_id: str, api_key: str, max_pages: int = 3) -> list[dict]:
    params = {"part": "snippet", "videoId": video_id, "maxResults": 100,
              "textFormat": "plainText", "order": "time"}
    comments = []
    for _ in range(max_pages):
        response = httpx.get(URL, params=params, headers={"X-goog-api-key": api_key}, timeout=20)
        response.raise_for_status()
        data = response.json()
        for item in data.get("items", []):
            top = item["snippet"]["topLevelComment"]
            # Vie privée : on ne garde ni le nom ni la chaîne de l'auteur
            comments.append({"id": top["id"], "video_id": video_id,
                             "text": top["snippet"]["textDisplay"],
                             "published_at": top["snippet"]["publishedAt"]})
        if "nextPageToken" not in data:
            break
        params["pageToken"] = data["nextPageToken"]
    return comments
