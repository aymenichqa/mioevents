"""Tests de l'API : événements, vidéos et import."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import config
from app.db.database import Comment, Session
from app.main import app
from app.pipeline import silver
from app.services import youtube
from app.services.youtube import extract_video_id

HEADERS = {"x-api-key": "test-cle"}


@pytest.fixture
def client():
    """Client de test avec la durée de vie de l'application."""
    with TestClient(app) as test_client:
        yield test_client


def test_extract_video_id():
    """Une URL valide donne l'identifiant, une URL inconnue échoue."""
    assert extract_video_id("https://youtu.be/abcdefghijk") == "abcdefghijk"
    with pytest.raises(ValueError):
        extract_video_id("https://example.com")


def test_health_and_access_control(client):
    """La santé répond sans clé, les routes protégées refusent sans clé."""
    assert client.get("/health").status_code == 200
    body = {"nom": "A", "competition": "B", "date": "2026-12-01", "equipe_a": "C", "equipe_b": "D"}
    assert client.post("/events", json=body).status_code == 401


def test_event_and_invalid_url(client):
    """On crée un événement, puis une URL invalide est refusée."""
    body = {
        "nom": "Match test",
        "competition": "Test",
        "date": "2026-12-02",
        "equipe_a": "Rouge",
        "equipe_b": "Bleu",
    }
    created = client.post("/events", json=body, headers=HEADERS)
    assert created.status_code == 200
    assert created.json()["id"] == "test-2026-12-02-rouge-bleu"
    assert client.post("/events", json=body, headers=HEADERS).status_code == 409
    bad = client.post(
        f"/events/{created.json()['id']}/videos",
        json={"url": "https://example.com", "source_type": "autre"},
        headers=HEADERS,
    )
    assert bad.status_code == 422


def fake_page(video_id: str, text: str = "Le match est bon, merci les joueurs") -> dict:
    """Fausse réponse de commentThreads avec un nom d'auteur à retirer."""
    return {
        "videoId": video_id,
        "items": [
            {
                "snippet": {
                    "topLevelComment": {
                        "id": f"c-{video_id}-1",
                        "snippet": {
                            "textDisplay": text,
                            "publishedAt": "2026-12-01T10:00:00Z",
                            "authorDisplayName": "Supporter Anonyme",
                        },
                    }
                }
            }
        ],
    }


def test_import_continue_et_sans_doublon(client, monkeypatch):
    """Une vidéo à commentaires coupés passe indisponible ; l'autre est importée sans doublon."""
    body = {
        "nom": "Match import",
        "competition": "Import",
        "date": "2026-12-03",
        "equipe_a": "Nord",
        "equipe_b": "Sud",
    }
    event_id = client.post("/events", json=body, headers=HEADERS).json()["id"]
    ok_id, blocked_id = "aaaaaaaaaa1", "bbbbbbbbbb2"
    for video_id in (ok_id, blocked_id):
        response = client.post(
            f"/events/{event_id}/videos",
            json={"url": f"https://youtu.be/{video_id}", "source_type": "resume"},
            headers=HEADERS,
        )
        assert response.status_code == 200

    def fake_fetch(video_id, api_key, max_pages=3):
        if video_id == blocked_id:
            raise youtube.CommentsDisabled("commentaires coupés")
        return [fake_page(video_id)]

    monkeypatch.setattr(youtube, "fetch_pages", fake_fetch)
    first = client.post(f"/events/{event_id}/import", headers=HEADERS)
    assert first.status_code == 200
    statuts = {item["video_id"]: item["statut"] for item in first.json()["videos"]}
    assert statuts[ok_id] == "importee"
    assert statuts[blocked_id] == "indisponible"

    bronze_file = Path(config.DATA_DIR) / "bronze" / event_id / ok_id
    assert list(bronze_file.glob("*.jsonl"))
    bronze_text = next(bronze_file.glob("*.jsonl")).read_text(encoding="utf-8")
    assert "authorDisplayName" not in bronze_text
    assert "Supporter Anonyme" not in bronze_text

    second = client.post(f"/events/{event_id}/import", headers=HEADERS)
    assert second.status_code == 200
    comments = client.get(f"/videos/{ok_id}/comments", headers=HEADERS).json()
    assert len(comments) == 1
    assert comments[0]["langue"] in {"fr", "en", "autre"}


def test_aucun_nom_auteur_apres_import(client, monkeypatch):
    """Aucun nom d'auteur ne reste après import : ni bronze, ni silver, ni base."""
    body = {
        "nom": "Match auteur",
        "competition": "Auteur",
        "date": "2026-12-04",
        "equipe_a": "Est",
        "equipe_b": "Ouest",
    }
    event_id = client.post("/events", json=body, headers=HEADERS).json()["id"]
    video_id = "cccccccccc3"
    client.post(
        f"/events/{event_id}/videos",
        json={"url": f"https://youtu.be/{video_id}", "source_type": "autre"},
        headers=HEADERS,
    )
    page = fake_page(video_id)
    snippet = page["items"][0]["snippet"]["topLevelComment"]["snippet"]
    snippet["authorChannelUrl"] = "https://youtube.com/@nom_interdit"
    snippet["authorChannelId"] = {"value": "UCINTERDIT"}
    monkeypatch.setattr(youtube, "fetch_pages", lambda *args, **kwargs: [page])
    assert client.post(f"/events/{event_id}/import", headers=HEADERS).status_code == 200

    bronze_dir = Path(config.DATA_DIR) / "bronze" / event_id / video_id
    bronze_text = next(bronze_dir.glob("*.jsonl")).read_text(encoding="utf-8")
    assert "Supporter Anonyme" not in bronze_text
    assert "nom_interdit" not in bronze_text
    assert "UCINTERDIT" not in bronze_text
    assert "author" not in bronze_text.lower()

    rows = silver.read_rows(silver.silver_path(event_id, video_id))
    assert len(rows) == 1
    assert all("author" not in key.lower() for key in rows[0])
    assert "Supporter Anonyme" not in json.dumps(rows, ensure_ascii=False)

    with Session() as session:
        stored = session.scalars(
            select(Comment).where(Comment.video_id == video_id)
        ).all()
        assert len(stored) == 1
        assert "Supporter Anonyme" not in stored[0].texte
        assert "nom_interdit" not in stored[0].texte
        columns = {column.name for column in Comment.__table__.columns}
        assert all("author" not in name.lower() for name in columns)
        assert all("auteur" not in name.lower() for name in columns)
