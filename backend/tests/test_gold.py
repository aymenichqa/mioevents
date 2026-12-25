"""Tests de la couche gold : partitions, gel par la purge, double comptage et textes."""

import json
from datetime import date, datetime, timedelta, timezone

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from app.db.database import Comment, Event, Session, Video
from app.main import app
from app.pipeline import gold, purge, silver

HEADERS = {"x-api-key": "test-cle"}


@pytest.fixture
def client():
    """Client de test avec la durée de vie de l'application."""
    with TestClient(app) as test_client:
        yield test_client


def seed(event_id: str, video_id: str, comments: list[tuple]) -> None:
    """Crée un événement, une vidéo et des commentaires (id, publié, collecté, ton, score)."""
    with Session.begin() as session:
        session.merge(Event(id=event_id, nom="Match gold", competition="Test", date=date(2026, 12, 1)))
        session.merge(Video(id=video_id, event_id=event_id, titre="Résumé", statut="importee"))
        for comment_id, publie, collecte, sentiment, score in comments:
            session.merge(
                Comment(
                    id=comment_id,
                    video_id=video_id,
                    texte=f"Texte secret {comment_id}",
                    published_at=publie,
                    fetched_at=collecte,
                    sentiment=sentiment,
                    sentiment_score=score,
                    langue="fr",
                )
            )


def write(event_id: str) -> dict:
    """Écrit le gold d'un événement."""
    with Session.begin() as session:
        return gold.write_gold(session, event_id)


def minuit(jours: int) -> datetime:
    """Minuit UTC, il y a N jours."""
    jour = date.today() - timedelta(days=jours)
    return datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc)


def test_partition_par_jour_de_collecte_sans_texte():
    """Une partition par jour de collecte, cinq tables, et aucun texte de commentaire."""
    event_id = "gold-2026-12-01-aaa-bbb"
    ancien, recent = minuit(3), minuit(1)
    seed(
        event_id,
        "goldVID0001",
        [
            ("g-1", ancien + timedelta(hours=20), ancien, "positif", 0.9),
            ("g-2", ancien + timedelta(hours=21), ancien, "negatif", 0.8),
            ("g-3", recent + timedelta(hours=9), recent, "neutre", 0.4),
        ],
    )
    resultat = write(event_id)
    assert resultat["partitions_ecrites"] == [ancien.date().isoformat(), recent.date().isoformat()]
    partition = gold.event_dir(event_id) / f"{gold.PREFIXE}{ancien.date().isoformat()}"
    assert sorted(path.name for path in partition.iterdir()) == [
        "couverture.parquet",
        "entites.parquet",
        "etiquettes.parquet",
        "moments.parquet",
        "termes.parquet",
        "ton.parquet",
    ]
    ton = pq.read_table(partition / "ton.parquet").to_pylist()
    assert {ligne["classe"]: ligne["commentaires"] for ligne in ton} == {"positif": 1, "negatif": 1}
    # Seul le nom de fichier « etiquettes » garde des identifiants ; aucun fichier n'a de texte.
    for path in gold.event_dir(event_id).rglob("*"):
        if path.is_file():
            assert b"Texte secret" not in path.read_bytes()
    journal = (gold.gold_root() / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(journal[-1])["evenement"] == event_id


def test_purge_fige_le_gold_et_le_tableau_de_bord_reste(client):
    """Après la purge, les textes partent mais les chiffres du tableau de bord restent."""
    event_id = "fige-2026-11-01-aaa-bbb"
    vieux = minuit(40)
    seed(
        event_id,
        "figeVID0001",
        [
            ("f-1", vieux + timedelta(hours=20), vieux, "positif", 0.9),
            ("f-2", vieux + timedelta(hours=20, minutes=5), vieux, "negatif", 0.9),
            ("f-3", vieux + timedelta(hours=21), vieux, "negatif", 0.9),
        ],
    )
    write(event_id)
    avant = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()
    assert avant["indicateurs"]["surs"] == 3
    assert len(avant["priorite"]) == 2

    with Session.begin() as session:
        detail = purge.purge_all(session, days=30)
    assert any(event_id in path for path in detail["gold_etiquettes"])

    apres = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()
    assert apres["indicateurs"] == avant["indicateurs"]
    assert apres["evolution"] == avant["evolution"]
    assert apres["priorite"] == []
    assert apres["conservation"]["figees"] == 1
    assert apres["conservation"]["textes_en_base"] == 0

    # Un nouveau passage du gold laisse la partition figée telle quelle.
    resultat = write(event_id)
    assert resultat["partitions_figees"] == [vieux.date().isoformat()]
    assert client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()["indicateurs"] == (
        avant["indicateurs"]
    )


def test_reimport_apres_gel_sans_double_comptage(client):
    """Une vidéo réimportée après le gel ne compte pas deux fois ses anciens commentaires."""
    event_id = "reimport-2026-11-01-aaa-bbb"
    video_id = "reimpVID001"
    vieux, aujourd_hui = minuit(40), minuit(0)
    publie = vieux + timedelta(hours=20)
    seed(event_id, video_id, [("r-1", publie, vieux, "positif", 0.9)])
    write(event_id)
    with Session.begin() as session:
        purge.purge_all(session, days=30)

    # Le même commentaire revient, avec un nouveau commentaire plus récent.
    seed(
        event_id,
        video_id,
        [
            ("r-1", publie, aujourd_hui, "positif", 0.9),
            ("r-2", publie + timedelta(days=1), aujourd_hui, "negatif", 0.9),
        ],
    )
    resultat = write(event_id)
    assert resultat["ecartes_deja_comptes"] == 1
    body = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()
    assert body["perimetre"]["sentiment"]["positif"] == 1
    assert body["perimetre"]["sentiment"]["negatif"] == 1


def test_partition_perimee_retiree():
    """Des commentaires qui changent de jour de collecte quittent l'ancienne partition."""
    event_id = "deplace-2026-12-01-aaa-bbb"
    jour_a, jour_b = minuit(5), minuit(2)
    seed(event_id, "deplVID0001", [("d-1", jour_a + timedelta(hours=3), jour_a, "neutre", 0.9)])
    write(event_id)
    seed(event_id, "deplVID0001", [("d-1", jour_a + timedelta(hours=3), jour_b, "neutre", 0.9)])
    resultat = write(event_id)
    assert resultat["partitions_retirees"] == [jour_a.date().isoformat()]
    assert list(gold.partitions(event_id)) == [jour_b.date().isoformat()]


def test_refus_si_le_silver_manque_en_base():
    """Le gold refuse d'écrire sur une base qui n'a pas tout le silver."""
    event_id = "absent-2026-12-01-aaa-bbb"
    seed(event_id, "absVID00001", [])
    silver.write_silver(
        event_id,
        "absVID00001",
        [
            {
                "id": "abs-1",
                "video_id": "absVID00001",
                "event_id": event_id,
                "texte": "Bon match",
                "published_at": minuit(1).isoformat(),
                "langue": "fr",
                "origine": "youtube",
                "collecte": minuit(1).date().isoformat(),
            }
        ],
    )
    with pytest.raises(ValueError, match="manquent en base"):
        write(event_id)


@pytest.mark.parametrize("tranche, attendu", [(60, 200), (120, 200), (1440, 200), (90, 422), (10, 422)])
def test_tranche_en_heures_pleines(client, tranche, attendu):
    """Le gold est horaire : le tableau de bord n'accepte que des heures pleines."""
    event_id = "tranche-2026-12-01-aaa-bbb"
    seed(event_id, "trancheVID1", [("t-1", minuit(1), minuit(1), "positif", 0.9)])
    write(event_id)
    reponse = client.get(f"/events/{event_id}/dashboard?tranche={tranche}", headers=HEADERS)
    assert reponse.status_code == attendu


def test_purge_zero_jour_n_est_pas_trente():
    """Une durée de zéro jour est respectée, et n'est pas remplacée par la valeur par défaut."""
    assert purge.cutoff(0) == date.today()
    assert purge.cutoff() == date.today() - timedelta(days=30)
