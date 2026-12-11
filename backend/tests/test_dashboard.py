"""Tests du tableau de bord et de la reconstruction de la base depuis le silver."""

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.db.database import Comment, Event, Session, Video
from app.main import app
from app.pipeline import rebuild, silver
from app.pipeline.export import export_path

HEADERS = {"x-api-key": "test-cle"}

ROWS = (
    # (id, heure, minute, sentiment, score, langue, repetitif)
    ("dash-1", 22, 10, "positif", 0.60, "fr", False),
    ("dash-2", 22, 20, "negatif", 0.90, "fr", False),
    ("dash-3", 7, 10, "negatif", 0.70, "fr", False),
    ("dash-4", 22, 30, "negatif", 0.95, "fr", True),
    ("dash-5", 22, 40, None, None, "autre", False),
    ("dash-6", 6, 0, "negatif", 0.40, "fr", False),
)


@pytest.fixture
def client():
    """Client de test avec la durée de vie de l'application."""
    with TestClient(app) as test_client:
        yield test_client


def seed_event() -> str:
    """Crée un événement de test avec une vidéo et cinq commentaires."""
    event_id = "dash-2026-12-08-aaa-bbb"
    with Session.begin() as session:
        session.merge(
            Event(id=event_id, nom="Match tableau", competition="Test", date=date(2026, 12, 8))
        )
        session.merge(
            Video(
                id="dashVID0001",
                event_id=event_id,
                titre="Résumé",
                chaine="Chaîne A",
                source_type="resume",
                statut="importee",
            )
        )
        for comment_id, hour, minute, sentiment, score, langue, repetitif in ROWS:
            moment = datetime(2026, 12, 9, hour, minute, tzinfo=timezone.utc)
            session.merge(
                Comment(
                    id=comment_id,
                    video_id="dashVID0001",
                    texte=f"Texte {comment_id}",
                    published_at=moment,
                    fetched_at=moment,
                    sentiment=sentiment,
                    sentiment_score=score,
                    langue=langue,
                    repetitif=repetitif,
                )
            )
    return event_id


def test_indicateurs_et_priorite(client):
    """Les indicateurs suivent les définitions, et la priorité trie les négatifs."""
    event_id = seed_event()
    response = client.get(f"/events/{event_id}/dashboard", headers=HEADERS)
    assert response.status_code == 200
    body = response.json()

    assert body["indicateurs"] == {
        "analyses": 4,
        "surs": 3,
        "incertains": 1,
        "barometre": pytest.approx(-33.3),
        "part_negatif": pytest.approx(66.7),
        "bruit": 2,
    }
    assert body["perimetre"]["total"] == 6
    assert body["tranche_minutes"] == 60
    assert body["seuil_confiance"] == 0.55
    assert body["fuseau"] == "Europe/Paris"
    assert body["premier_commentaire"] == "2026-12-09T06:00:00+00:00"
    assert [item["total"] for item in body["evolution"]] == [1, 1, 4]
    assert body["actualise_le"] == "2026-12-09T22:40:00+00:00"

    video = body["videos"][0]
    assert video["chaine"] == "Chaîne A"
    assert video["source_type"] == "resume"
    assert video["analyses"] == 4
    assert video["surs"] == 3
    assert video["incertains"] == 1

    # L'incertain (score 0,40) n'entre pas dans la priorité.
    priorite = body["priorite"]
    assert [item["id"] for item in priorite] == ["dash-2", "dash-3"]
    assert priorite[0]["score"] == 90
    assert priorite[0]["lien"] == (
        "https://www.youtube.com/watch?v=dashVID0001&lc=dash-2"
    )
    assert set(priorite[0]) == {
        "id",
        "texte",
        "published_at",
        "langue",
        "video_id",
        "score",
        "lien",
    }


def test_incertitude_suit_le_seuil(client, monkeypatch):
    """Un seuil plus haut passe les commentaires en incertain et vide les parts."""
    event_id = seed_event()
    monkeypatch.setattr(config, "SEUIL_CONFIANCE", 0.95)
    body = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()
    assert body["seuil_confiance"] == 0.95
    assert body["indicateurs"] == {
        "analyses": 4,
        "surs": 0,
        "incertains": 4,
        "barometre": 0.0,
        "part_negatif": 0.0,
        "bruit": 2,
    }
    assert body["priorite"] == []
    assert body["termes"]["frequents"] == []


def test_evenement_sans_commentaire(client):
    """Un événement vide donne des indicateurs à zéro, sans erreur."""
    event_id = "vide-2026-12-08-aaa-bbb"
    with Session.begin() as session:
        session.merge(
            Event(id=event_id, nom="Match vide", competition="Test", date=date(2026, 12, 8))
        )
    body = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()
    assert body["indicateurs"] == {
        "analyses": 0,
        "surs": 0,
        "incertains": 0,
        "barometre": 0.0,
        "part_negatif": 0.0,
        "bruit": 0,
    }
    assert body["premier_commentaire"] is None
    assert body["termes"] == {"frequents": [], "negatifs": [], "minimum": 5}
    assert body["entites"]["liste"] == []
    assert body["themes"]["themes"] == []
    assert body["themes"]["calcule"] is False
    assert body["evolution"] == []
    assert body["priorite"] == []
    assert body["actualise_le"] is None
    assert client.get("/events/inconnu/dashboard", headers=HEADERS).status_code == 404


def test_reconstruction_depuis_silver(client, tmp_path):
    """La base se reconstruit depuis le silver, avec le sentiment exporté."""
    event_id = "rebuild-2026-12-09-aaa-bbb"
    video_id = "rebuildVID01"
    debut = datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc)
    rows = []
    for index in range(7):
        texte = "Merci pour le résumé" if index < 5 else f"Le match était bon, avis {index}"
        rows.append(
            {
                "id": f"reb-{index}",
                "video_id": video_id,
                "event_id": event_id,
                "texte": texte,
                "published_at": (debut.replace(minute=index)).isoformat(),
                "langue": "fr",
                "origine": "youtube",
                "collecte": "2026-12-09",
            }
        )
    silver.write_silver(event_id, video_id, rows)

    export = {
        "evenement": {
            "id": event_id,
            "nom": "Match reconstruit",
            "competition": "Ligue test",
            "date": "2026-12-09",
            "suivi": True,
        },
        "videos": [
            {
                "id": video_id,
                "titre": "Résumé reconstruit",
                "chaine": "Chaîne B",
                "source_type": "resume",
                "statut": "importee",
            }
        ],
        "commentaires": {
            "reb-6": {"sentiment": "negatif", "sentiment_score": 0.88, "theme": None},
            "reb-0": {"sentiment": "positif", "sentiment_score": 0.77, "theme": None},
            "reb-5": {"sentiment": "neutre", "sentiment_score": 0.55, "theme": None},
        },
    }
    path = export_path(event_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")

    result = rebuild.rebuild(event_id, vider=True)
    assert result["commentaires"] == 7
    assert result["videos"] == 1
    assert result["repetitifs"] == 5
    assert result["sentiments"] == 2

    with Session() as session:
        event = session.get(Event, event_id)
        assert event.nom == "Match reconstruit"
        assert event.competition == "Ligue test"
        assert event.suivi is True
        video = session.get(Video, video_id)
        assert video.chaine == "Chaîne B"
        assert session.get(Comment, "reb-6").sentiment == "negatif"
        assert session.get(Comment, "reb-6").sentiment_score == 0.88
        # Les répétitifs restent sans sentiment, même si l'export en contient un.
        assert session.get(Comment, "reb-0").sentiment is None
        assert session.get(Comment, "reb-1").repetitif is True
        assert len(session.query(Comment).filter_by(video_id=video_id).all()) == 7

    stats = client.get(f"/events/{event_id}/stats", headers=HEADERS).json()
    assert stats["total"] == 7
    assert stats["analyses"] == 2
    assert stats["repetitifs"] == 5

    # Deuxième passage : aucun doublon.
    rebuild.rebuild(event_id)
    with Session() as session:
        assert len(session.query(Comment).filter_by(video_id=video_id).all()) == 7
