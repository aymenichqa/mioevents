"""Tests de l'API : événements, vidéos et import."""

import json
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import config
from app.db.database import Comment, Event, Session, Video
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
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "cle-youtube-test")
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
    assert comments[0]["langue"] in {"fr", "en", "ar", "autre"}
    # Le bronze du jour est remplacé : deux imports ne gardent qu'une copie des pages.
    lignes = next(bronze_file.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    assert len(lignes) == 1
    assert second.json()["a_analyser"] == 1
    # L'import réécrit aussi le gold : le tableau de bord compte le commentaire.
    assert second.json()["gold"] == "écrit"
    tableau = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()
    assert tableau["perimetre"]["total"] == 1


def test_import_sans_cle_youtube(client, monkeypatch):
    """Sans clé YouTube, l'import est refusé clairement, sans rien écrire."""
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "")
    body = {"nom": "Sans cle", "competition": "Cle", "date": "2026-12-05",
            "equipe_a": "Haut", "equipe_b": "Bas"}
    event_id = client.post("/events", json=body, headers=HEADERS).json()["id"]
    response = client.post(f"/events/{event_id}/import", headers=HEADERS)
    assert response.status_code == 503
    assert "YOUTUBE_API_KEY" in response.json()["detail"]


def test_import_s_arrete_au_quota(client, monkeypatch):
    """Un quota épuisé arrête la collecte : les vidéos suivantes ne sont pas lues."""
    body = {"nom": "Quota", "competition": "Quota", "date": "2026-12-06",
            "equipe_a": "Gauche", "equipe_b": "Droite"}
    event_id = client.post("/events", json=body, headers=HEADERS).json()["id"]
    for video_id in ("qqqqqqqqqq1", "qqqqqqqqqq2"):
        client.post(f"/events/{event_id}/videos",
                    json={"url": f"https://youtu.be/{video_id}"}, headers=HEADERS)
    appels = []

    def fake_fetch(video_id, api_key, max_pages=3):
        appels.append(video_id)
        raise youtube.QuotaDepasse("quota")

    monkeypatch.setattr(youtube, "fetch_pages", fake_fetch)
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "cle-youtube-test")
    response = client.post(f"/events/{event_id}/import", headers=HEADERS)
    assert response.status_code == 200
    assert [item["statut"] for item in response.json()["videos"]] == ["quota", "quota"]
    assert appels == ["qqqqqqqqqq1"]


class FausseReponse:
    """Réponse HTTP minimale : un code et un corps JSON."""

    def __init__(self, status_code, body):
        self.status_code = status_code
        self.body = body

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("erreur", request=None, response=None)


@pytest.mark.parametrize(
    ("raison", "attendue"),
    [
        ("commentsDisabled", youtube.CommentsDisabled),
        ("quotaExceeded", youtube.QuotaDepasse),
        ("forbidden", httpx.HTTPStatusError),
    ],
)
def test_erreur_403_selon_la_raison(monkeypatch, raison, attendue):
    """Un 403 se lit selon sa raison : commentaires coupés, quota ou autre erreur."""
    corps = {"error": {"errors": [{"reason": raison}]}}
    monkeypatch.setattr(youtube.httpx, "get", lambda *args, **kwargs: FausseReponse(403, corps))
    with pytest.raises(attendue):
        youtube.fetch_pages("abcdefghijk", "cle")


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
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "cle-youtube-test")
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


def test_stats_evenement(client):
    """Les statistiques séparent total, analysés, hors périmètre et répétitifs."""
    event_id = "stats-2026-12-05-nord-sud"
    with Session.begin() as session:
        session.merge(
            Event(
                id=event_id,
                nom="Match stats",
                competition="Stats",
                date=date(2026, 12, 5),
            )
        )
        session.merge(
            Video(
                id="statsVID001",
                event_id=event_id,
                titre="Résumé",
                source_type="resume",
                statut="importee",
            )
        )
        session.merge(
            Video(
                id="statsVID002",
                event_id=event_id,
                titre="Réactions",
                source_type="reactions",
                statut="importee",
            )
        )
        rows = [
            ("st-1", "statsVID001", "positif", 0, "fr", False),
            ("st-2", "statsVID001", "negatif", 5, "fr", False),
            ("st-3", "statsVID002", "neutre", 12, "en", False),
            ("st-4", "statsVID002", None, 15, "fr", False),
            ("st-5", "statsVID001", "positif", 31, "fr", False),
            ("st-6", "statsVID002", "positif", 16, "autre", False),
            ("st-7", "statsVID001", "negatif", 32, "fr", True),
        ]
        for comment_id, video_id, label, minutes, langue, repetitif in rows:
            session.merge(
                Comment(
                    id=comment_id,
                    video_id=video_id,
                    texte="Texte",
                    published_at=datetime(2026, 12, 5, 10, minutes, tzinfo=timezone.utc),
                    langue=langue,
                    repetitif=repetitif,
                    sentiment=label,
                )
            )

    response = client.get(f"/events/{event_id}/stats?tranche=10", headers=HEADERS)
    assert response.status_code == 200
    stats = response.json()
    assert stats["total"] == 7
    assert stats["analyses"] == 4
    assert stats["hors_perimetre"] == 1
    assert stats["repetitifs"] == 1
    assert stats["sentiment"] == {
        "positif": 2,
        "neutre": 1,
        "negatif": 1,
        "non_analyse": 1,
    }
    assert stats["tranche_minutes"] == 10
    assert [item["total"] for item in stats["evolution"]] == [2, 3, 2]
    assert stats["evolution"][0]["debut"] == "2026-12-05T10:00:00+00:00"
    assert stats["evolution"][1]["hors_perimetre"] == 1
    assert stats["evolution"][2]["repetitifs"] == 1
    par_video = {item["video_id"]: item for item in stats["par_video"]}
    assert par_video["statsVID001"]["total"] == 4
    assert par_video["statsVID001"]["analyses"] == 3
    assert par_video["statsVID001"]["repetitifs"] == 1
    assert par_video["statsVID002"]["sentiment"]["non_analyse"] == 1
    assert par_video["statsVID002"]["hors_perimetre"] == 1
    assert client.get("/events/inconnu/stats", headers=HEADERS).status_code == 404

    filtres = client.get(
        "/videos/statsVID001/comments?sentiment=positif", headers=HEADERS
    ).json()
    assert len(filtres) == 2
    assert filtres[0]["repetitif"] is False
    assert client.get(
        "/videos/statsVID001/comments?limite=1", headers=HEADERS
    ).json()[0]["id"] == "st-1"
