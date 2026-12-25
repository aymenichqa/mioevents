"""Tests de l'annotation humaine : file à l'aveugle, accord, jeu retenu et purge."""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db.database import Annotation, Comment, Event, Session, Video
from app.main import app
from app.modele import annotation
from app.pipeline import purge

HEADERS = {"x-api-key": "test-cle"}
EVENT = "annot-2026-12-11-aaa-bbb"


@pytest.fixture
def client(monkeypatch):
    """Client de test ; une base d'annotations vide et un jeu de test fixe."""
    monkeypatch.setattr(annotation, "test_ids", lambda path=None: {"an-test"})
    with Session.begin() as session:
        session.execute(delete(Annotation))
        session.execute(delete(Comment))
        moment = datetime.now(timezone.utc)
        session.merge(Event(id=EVENT, nom="Match annoté", competition="Test", date=date(2026, 12, 11)))
        session.merge(Video(id="annotVID001", event_id=EVENT, statut="importee"))
        for comment_id, langue, repetitif in (
            ("an-fr-1", "fr", False),
            ("an-fr-2", "fr", False),
            ("an-en-1", "en", False),
            ("an-test", "fr", False),
            ("an-rep", "fr", True),
            ("an-autre", "autre", False),
        ):
            session.add(
                Comment(
                    id=comment_id,
                    video_id="annotVID001",
                    texte=f"Texte {comment_id}",
                    published_at=moment,
                    fetched_at=moment,
                    langue=langue,
                    repetitif=repetitif,
                    sentiment="positif",
                    sentiment_score=0.9,
                )
            )
    with TestClient(app) as test_client:
        yield test_client


def annoter(client, comment_id, annotateur, ton, **drapeaux):
    """Envoie une annotation et renvoie la réponse."""
    corps = {"comment_id": comment_id, "annotateur": annotateur, "ton": ton, **drapeaux}
    return client.post("/annotation", json=corps, headers=HEADERS)


def test_file_a_l_aveugle_hors_jeu_de_test(client):
    """La file ne montre ni le ton du modèle, ni le jeu de test, ni les hors périmètre."""
    vus = set()
    for _ in range(5):
        reponse = client.get("/annotation/suivant?annotateur=1", headers=HEADERS).json()
        commentaire = reponse["commentaire"]
        if commentaire is None:
            break
        assert "sentiment" not in commentaire and "score" not in commentaire
        vus.add(commentaire["id"])
        assert annoter(client, commentaire["id"], "1", "neutre").status_code == 200
    assert vus == {"an-fr-1", "an-fr-2", "an-en-1"}


def test_double_annotation_d_abord(client):
    """Ce que l'autre annotateur a déjà lu passe en premier."""
    annoter(client, "an-fr-2", "1", "positif")
    reponse = client.get("/annotation/suivant?annotateur=2&langue=fr", headers=HEADERS).json()
    assert reponse["commentaire"]["id"] == "an-fr-2"


def test_accord_et_jeu_retenu(client):
    """Seuls les commentaires où les deux annotateurs s'accordent entrent dans le jeu."""
    annoter(client, "an-fr-1", "1", "positif")
    annoter(client, "an-fr-1", "2", "positif")
    annoter(client, "an-fr-2", "1", "positif")
    bilan = annoter(client, "an-fr-2", "2", "negatif", ironie=True).json()
    assert bilan["doubles"] == 2
    assert bilan["accords"] == 1
    assert bilan["accord"] == 50.0
    assert bilan["retenus"]["fr"]["positif"] == 1
    with Session() as session:
        jeu = annotation.jeu_retenu(session)
    assert [ligne["id"] for ligne in jeu] == ["an-fr-1"]
    assert jeu[0]["ton"] == "positif" and jeu[0]["evenement"] == EVENT

    # Une nouvelle réponse remplace l'ancienne.
    bilan = annoter(client, "an-fr-2", "2", "positif").json()
    assert bilan["accords"] == 2


def test_refus(client):
    """Ton inconnu, annotateur inconnu et jeu de test sont refusés."""
    assert annoter(client, "an-fr-1", "1", "content").status_code == 422
    assert annoter(client, "an-fr-1", "3", "positif").status_code == 422
    assert annoter(client, "an-test", "1", "positif").status_code == 422
    assert annoter(client, "inconnu", "1", "positif").status_code == 422


def test_la_purge_retire_les_annotations(client):
    """Une annotation part avec son commentaire, au bout des 30 jours."""
    annoter(client, "an-fr-1", "1", "positif")
    vieux = datetime.now(timezone.utc) - timedelta(days=40)
    with Session.begin() as session:
        session.get(Comment, "an-fr-1").fetched_at = vieux
    with Session.begin() as session:
        purge.purge_database(session, days=30)
    with Session() as session:
        assert session.get(Annotation, ("an-fr-1", "1")) is None
        assert session.get(Comment, "an-fr-2") is not None


def test_passer_un_commentaire(client):
    """Un commentaire passé pendant la séance n'est plus proposé."""
    premier = client.get("/annotation/suivant?annotateur=1&langue=fr", headers=HEADERS).json()
    passe = premier["commentaire"]["id"]
    suite = client.get(
        f"/annotation/suivant?annotateur=1&langue=fr&exclure={passe}", headers=HEADERS
    ).json()
    assert suite["commentaire"]["id"] != passe
