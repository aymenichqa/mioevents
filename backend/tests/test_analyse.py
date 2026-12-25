"""Tests de l'analyse lancée depuis l'interface, en tâche de fond."""

import time
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.db.database import Comment, Event, Session, Video
from app.main import app
from app.pipeline import analyse, gold
from app.services import sentiment, themes

HEADERS = {"x-api-key": "test-cle"}


@pytest.fixture
def client():
    """Client de test avec la durée de vie de l'application."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def modeles_factices(monkeypatch):
    """Remplace les deux modèles par des réponses fixes, sans téléchargement."""
    monkeypatch.setattr(
        sentiment,
        "analyze_batch",
        lambda texts: [{"sentiment": "positif", "score": 0.9} for _ in texts],
    )
    monkeypatch.setattr(themes, "embed", lambda texts: [[1.0] for _ in texts])


def seed(event_id: str) -> None:
    """Un événement avec trois commentaires à analyser et un hors langue."""
    moment = datetime(2026, 12, 10, 21, 0, tzinfo=timezone.utc)
    with Session.begin() as session:
        session.merge(Event(id=event_id, nom="Match analyse", competition="Test", date=date(2026, 12, 10)))
        video_id = f"vid-{event_id[:8]}"
        session.merge(Video(id=video_id, event_id=event_id, statut="importee"))
        for index, langue in enumerate(("fr", "en", "ar", "autre")):
            session.merge(
                Comment(
                    id=f"{event_id[:8]}-{index}",
                    video_id=video_id,
                    texte=f"Commentaire {index}",
                    published_at=moment,
                    fetched_at=moment,
                    langue=langue,
                )
            )


def attendre_fin(client, event_id: str) -> dict:
    """Interroge l'état jusqu'à la fin de l'analyse, cinq secondes au plus."""
    for _ in range(100):
        etat = client.get(f"/events/{event_id}/analyse", headers=HEADERS).json()
        if etat["etat"] != "en_cours":
            return etat
        time.sleep(0.05)
    raise AssertionError(f"l'analyse ne se termine pas : {etat}")


def test_analyse_depuis_l_interface(client, modeles_factices):
    """L'analyse étiquette le ton et les thèmes, puis écrit le gold."""
    event_id = "analyse-2026-12-10-aaa-bbb"
    seed(event_id)
    liste = {item["id"]: item for item in client.get("/events", headers=HEADERS).json()}
    assert liste[event_id]["commentaires"] == 4
    assert liste[event_id]["a_analyser"] == 3

    reponse = client.post(f"/events/{event_id}/analyse", headers=HEADERS)
    assert reponse.status_code == 202
    etat = attendre_fin(client, event_id)
    assert etat["etat"] == "termine"
    assert etat["resultats"]["ton"] == 3
    assert etat["resultats"]["themes"] == 3

    liste = {item["id"]: item for item in client.get("/events", headers=HEADERS).json()}
    assert liste[event_id]["a_analyser"] == 0
    assert gold.partitions(event_id)
    tableau = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()
    assert tableau["indicateurs"]["surs"] == 3


def test_une_seule_analyse_a_la_fois(client, monkeypatch):
    """Une deuxième demande pendant une analyse reçoit 409."""
    event_id = "attente-2026-12-10-aaa-bbb"
    seed(event_id)
    monkeypatch.setitem(analyse._etats, "autre-evenement", {"etat": "en_cours"})
    reponse = client.post(f"/events/{event_id}/analyse", headers=HEADERS)
    assert reponse.status_code == 409


def test_erreur_visible(client, modeles_factices, monkeypatch):
    """Une erreur du modèle est rendue lisible, sans planter l'API."""
    event_id = "echec-2026-12-10-aaa-bbb"
    seed(event_id)

    def panne(texts):
        raise OSError("modèle introuvable")

    monkeypatch.setattr(sentiment, "analyze_batch", panne)
    client.post(f"/events/{event_id}/analyse", headers=HEADERS)
    etat = attendre_fin(client, event_id)
    assert etat["etat"] == "erreur"
    assert "modèle introuvable" in etat["message"]
    assert client.get("/events/inconnu/analyse", headers=HEADERS).json()["etat"] == "aucune"
    assert client.post("/events/inconnu/analyse", headers=HEADERS).status_code == 404
