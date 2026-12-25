"""Tests des corrections depuis l'interface : modifier ou supprimer un match, retirer une vidéo."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from sqlalchemy import inspect, text

from app.db.database import Annotation, Comment, Event, Session, Video, engine, init_db
from app.main import app
from app.pipeline import bronze, gold, silver

HEADERS = {"x-api-key": "test-cle"}


@pytest.fixture
def client():
    """Client de test avec la durée de vie de l'application."""
    with TestClient(app) as test_client:
        yield test_client


def jour(jours: int) -> datetime:
    """Minuit UTC, il y a N jours."""
    d = date.today() - timedelta(days=jours)
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def match(event_id: str, videos: dict[str, int]) -> None:
    """Crée un événement et ses vidéos, avec N commentaires analysés chacune.

    Chaque vidéo reçoit aussi un bronze et un silver, comme après un vrai import,
    puis le gold de l'événement est écrit.
    """
    collecte = jour(1)
    with Session.begin() as session:
        session.merge(Event(id=event_id, nom="Match à corriger", competition="Test", date=date(2026, 12, 1)))
        for video_id, nombre in videos.items():
            session.merge(Video(id=video_id, event_id=event_id, titre=video_id, statut="importee"))
            lignes = []
            for i in range(nombre):
                comment_id = f"{video_id}-{i}"
                publie = collecte + timedelta(hours=20, minutes=i)
                session.merge(
                    Comment(
                        id=comment_id,
                        video_id=video_id,
                        texte=f"Commentaire de test {i}",
                        published_at=publie,
                        fetched_at=collecte,
                        sentiment="negatif" if i % 2 else "positif",
                        sentiment_score=0.9,
                        langue="fr",
                    )
                )
                lignes.append({"id": comment_id, "texte": f"Commentaire de test {i}", "published_at": publie.isoformat()})
            silver.write_silver(
                event_id,
                video_id,
                silver.rows_from_comments(lignes, event_id, video_id, day=collecte.date()),
            )
            bronze.write_bronze(event_id, video_id, [{"items": []}], day=collecte.date())
    with Session.begin() as session:
        gold.write_gold(session, event_id)


def videos_du_gold(event_id: str) -> set[str]:
    """Vidéos présentes dans la table ton du gold."""
    return {ligne["video_id"] for ligne in gold.read_gold(event_id)["ton"]}


def test_renommer_garde_l_identifiant(client):
    """Le nom change en base et dans la fiche gold ; l'identifiant reste le même."""
    event_id = "ges-2026-12-01-aaa-bbb"
    match(event_id, {"gesRenom001": 2})
    reponse = client.patch(f"/events/{event_id}", json={"nom": "  Real  Madrid - Osasuna "}, headers=HEADERS)
    assert reponse.status_code == 200
    assert reponse.json()["nom"] == "Real Madrid - Osasuna"
    with Session() as session:
        assert session.get(Event, event_id).nom == "Real Madrid - Osasuna"
    fiche = json.loads((gold.event_dir(event_id) / "evenement.json").read_text(encoding="utf-8"))
    assert fiche["nom"] == "Real Madrid - Osasuna" and fiche["id"] == event_id

    assert client.patch(f"/events/{event_id}", json={"nom": "   "}, headers=HEADERS).status_code == 422
    assert client.patch("/events/ges-inconnu", json={"nom": "X"}, headers=HEADERS).status_code == 404
    assert client.patch(f"/events/{event_id}", json={"nom": "X"}).status_code == 401


def test_modifier_competition_et_date(client):
    """La compétition et la date changent en base et dans la fiche gold, pas l'identifiant."""
    event_id = "ges-2026-12-02-aaa-ggg"
    match(event_id, {"gesModif001": 1})
    reponse = client.patch(
        f"/events/{event_id}", json={"competition": "Copa del Rey", "date": "2026-12-03"}, headers=HEADERS
    )
    assert reponse.status_code == 200
    assert reponse.json() == {
        "id": event_id,
        "nom": "Match à corriger",
        "competition": "Copa del Rey",
        "date": "2026-12-03",
    }
    fiche = json.loads((gold.event_dir(event_id) / "evenement.json").read_text(encoding="utf-8"))
    assert (fiche["competition"], fiche["date"]) == ("Copa del Rey", "2026-12-03")
    assert client.patch(f"/events/{event_id}", json={"date": "pas une date"}, headers=HEADERS).status_code == 422


def test_supprimer_un_match_vide_ou_confirme(client):
    """Un match vide part directement ; un match avec des données demande une confirmation."""
    vide = client.post(
        "/events",
        json={"nom": "Erreur", "competition": "Test", "date": "2026-12-02", "equipe_a": "A", "equipe_b": "B"},
        headers=HEADERS,
    ).json()["id"]
    assert client.delete(f"/events/{vide}", headers=HEADERS).status_code == 200
    with Session() as session:
        assert session.get(Event, vide) is None

    plein = "ges-2026-12-03-aaa-ccc"
    match(plein, {"gesPlein001": 2})
    with Session.begin() as session:
        session.add(Annotation(comment_id="gesPlein001-0", annotateur="A", ton="positif"))
    refus = client.delete(f"/events/{plein}?confirmer=autre-chose", headers=HEADERS)
    assert refus.status_code == 409
    assert "confirmation" in refus.json()["detail"]
    with Session() as session:
        assert session.get(Event, plein) is not None

    reponse = client.delete(f"/events/{plein}?confirmer={plein}", headers=HEADERS)
    assert reponse.status_code == 200
    assert reponse.json() == {
        "evenement": plein,
        "nom": "Match à corriger",
        "videos": 1,
        "commentaires": 2,
        "annotations": 1,
    }
    with Session() as session:
        assert session.get(Event, plein) is None
        assert session.get(Comment, "gesPlein001-0") is None
        assert session.get(Annotation, ("gesPlein001-0", "A")) is None
    assert not gold.event_dir(plein).exists()
    assert not silver.silver_path(plein, "gesPlein001").exists()
    journal = (gold.gold_root() / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(journal[-1])["evenement"] == plein and "supprime_le" in json.loads(journal[-1])
    assert client.delete("/events/ges-inconnu", headers=HEADERS).status_code == 404


def test_une_video_ne_change_pas_de_match(client):
    """Ajouter une vidéo déjà suivie dans un autre match est refusé : ses fichiers sont ailleurs."""
    match("ges-2026-12-07-aaa-hhh", {"gesDejaPris": 1})
    autre = client.post(
        "/events",
        json={"nom": "Autre", "competition": "Test", "date": "2026-12-07", "equipe_a": "X", "equipe_b": "Y"},
        headers=HEADERS,
    ).json()["id"]
    refus = client.post(
        f"/events/{autre}/videos", json={"url": "https://youtu.be/gesDejaPris"}, headers=HEADERS
    )
    assert refus.status_code == 409
    with Session() as session:
        assert session.get(Video, "gesDejaPris").event_id == "ges-2026-12-07-aaa-hhh"


def test_retirer_une_video_reecrit_le_gold(client):
    """La vidéo part avec ses commentaires, ses annotations, son bronze et son silver ; l'autre reste."""
    event_id = "ges-2026-12-04-aaa-ddd"
    match(event_id, {"gesErreur01": 3, "gesBonne001": 2})
    with Session.begin() as session:
        session.add(Annotation(comment_id="gesErreur01-0", annotateur="A", ton="positif"))
    assert videos_du_gold(event_id) == {"gesErreur01", "gesBonne001"}

    liste = client.get(f"/events/{event_id}/videos", headers=HEADERS).json()
    assert {(v["id"], v["commentaires"], v["retirable"]) for v in liste} == {
        ("gesErreur01", 3, True),
        ("gesBonne001", 2, True),
    }

    reponse = client.delete("/videos/gesErreur01", headers=HEADERS)
    assert reponse.status_code == 200
    assert reponse.json() == {
        "video": "gesErreur01",
        "evenement": event_id,
        "commentaires": 3,
        "annotations": 1,
        "gold_reecrit": True,
    }
    with Session() as session:
        assert session.get(Video, "gesErreur01") is None
        assert session.get(Comment, "gesErreur01-0") is None
        assert session.get(Annotation, ("gesErreur01-0", "A")) is None
        assert session.get(Comment, "gesBonne001-0") is not None
    assert videos_du_gold(event_id) == {"gesBonne001"}
    assert not silver.silver_path(event_id, "gesErreur01").exists()
    assert not bronze.bronze_path(event_id, "gesErreur01", date.today()).parent.exists()
    assert silver.silver_path(event_id, "gesBonne001").exists()
    assert [v["id"] for v in client.get(f"/events/{event_id}/videos", headers=HEADERS).json()] == [
        "gesBonne001"
    ]
    assert client.delete("/videos/gesErreur01", headers=HEADERS).status_code == 404


def test_video_figee_par_la_purge_refusee(client):
    """Une vidéo déjà figée dans le gold ne peut plus être retirée : rien n'est effacé."""
    event_id = "ges-2026-12-05-aaa-eee"
    match(event_id, {"gesFigee001": 2})
    for path in gold.partitions(event_id).values():
        (path / "etiquettes.parquet").unlink()
    assert client.get(f"/events/{event_id}/videos", headers=HEADERS).json()[0]["retirable"] is False
    refus = client.delete("/videos/gesFigee001", headers=HEADERS)
    assert refus.status_code == 409
    assert "figée" in refus.json()["detail"]
    with Session() as session:
        assert session.get(Video, "gesFigee001") is not None
    assert silver.silver_path(event_id, "gesFigee001").exists()


def test_echec_du_gold_remet_tout_en_place(client, monkeypatch):
    """Si la réécriture du gold échoue, la base et les fichiers reviennent à l'état d'avant."""
    event_id = "ges-2026-12-06-aaa-fff"
    match(event_id, {"gesEchec001": 2})

    def panne(session, event_id):
        raise ValueError("panne simulée")

    monkeypatch.setattr(gold, "write_gold", panne)
    refus = client.delete("/videos/gesEchec001", headers=HEADERS)
    assert refus.status_code == 409
    with Session() as session:
        assert session.get(Video, "gesEchec001") is not None
        assert session.get(Comment, "gesEchec001-1") is not None
    assert silver.silver_path(event_id, "gesEchec001").exists()
    assert bronze.bronze_path(event_id, "gesEchec001", jour(1).date()).exists()


def test_creation_refuse_un_nom_vide_ou_des_equipes_sans_lettres_latines(client):
    """Un champ vide, ou une équipe sans lettre latine, donnerait un identifiant incomplet."""
    base = {"nom": "Match", "competition": "Liga", "date": "2026-12-08", "equipe_a": "Real", "equipe_b": "Betis"}
    assert client.post("/events", json={**base, "nom": "  "}, headers=HEADERS).status_code == 422
    assert client.post("/events", json={**base, "equipe_b": "ريال بيتيس"}, headers=HEADERS).status_code == 422
    cree = client.post("/events", json={**base, "nom": " Real  -  Betis "}, headers=HEADERS).json()
    assert cree["id"] == "liga-2026-12-08-real-betis" and cree["nom"] == "Real - Betis"


def test_init_db_retire_l_ancienne_colonne_suivi():
    """Une base créée avant le retrait de event.suivi perd la colonne, et garde ses matchs."""
    with engine.begin() as connexion:
        connexion.execute(text("ALTER TABLE event ADD COLUMN suivi BOOLEAN NOT NULL DEFAULT FALSE"))
    init_db()
    assert "suivi" not in {c["name"] for c in inspect(engine).get_columns("event")}
    with Session.begin() as session:
        session.merge(Event(id="ges-2026-12-09-aaa-iii", nom="Après", competition="Test", date=date(2026, 12, 9)))
