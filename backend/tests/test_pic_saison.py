"""Tests de l'explication du pic de négatif et de la vue de saison."""

import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.db.database import Comment, Event, Session, Video
from app.main import app
from app.pipeline import gold
from app.services import entites

HEADERS = {"x-api-key": "test-cle"}


@pytest.fixture
def client():
    """Client de test avec la durée de vie de l'application."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def dictionnaire(tmp_path, monkeypatch):
    """Dictionnaire d'entités de test, commun aux deux matchs."""
    monkeypatch.setattr(entites, "ENTITES_DIR", tmp_path)
    contenu = {"joueurs": {"Vinicius": ["Vini"]}, "equipes": {}, "entraineurs": {}}
    for event_id in ("pic-2026-12-01-aaa-bbb", "pic-2026-12-05-aaa-ccc", "pic-2026-12-06-aaa-ddd"):
        (tmp_path / f"{event_id}.json").write_text(json.dumps(contenu), encoding="utf-8")


def seed(event_id: str, jour: date, lignes: list[tuple]) -> None:
    """Crée un match, une vidéo et des commentaires (heure, ton, thème, texte)."""
    video_id = f"v{event_id[-7:]}"
    with Session.begin() as session:
        session.merge(Event(id=event_id, nom=event_id, competition="Test", date=jour))
        session.merge(Video(id=video_id, event_id=event_id, titre="Réactions", statut="importee"))
        for numero, (heure, ton, theme, texte) in enumerate(lignes):
            moment = datetime(jour.year, jour.month, jour.day, heure, numero % 60, tzinfo=timezone.utc)
            session.merge(
                Comment(
                    id=f"{event_id}-{numero}",
                    video_id=video_id,
                    texte=texte,
                    published_at=moment,
                    fetched_at=moment,
                    sentiment=ton,
                    sentiment_score=0.9,
                    theme=theme,
                    langue="fr",
                )
            )
    with Session.begin() as session:
        gold.write_gold(session, event_id)


def match_tendu() -> list[tuple]:
    """Une heure calme, puis une heure où l'arbitrage fait monter le négatif."""
    calme = [(20, "positif", "joueurs", "superbe match de Vini")] * 20 + [
        (20, "negatif", "tactique", "milieu trop lent")
    ] * 5
    tendu = [(21, "negatif", "arbitrage", "arbitre honteux penalty volé Vini")] * 18 + [
        (21, "positif", "joueurs", "quel but")
    ] * 7
    return calme + tendu


def test_pic_explique_par_theme_termes_noms_et_video(client, dictionnaire):
    """Le pic tombe sur l'heure tendue, avec son thème, ses mots et le nom cité."""
    event_id = "pic-2026-12-01-aaa-bbb"
    seed(event_id, date(2026, 12, 1), match_tendu())
    pic = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()["pic"]
    tranche = pic["tranche"]
    assert pic["regle"] == {"part": 40.0, "minimum": 20}
    assert tranche["debut"] == "2026-12-01T21:00:00+00:00"
    assert (tranche["surs"], tranche["negatifs"], tranche["part_negatif"]) == (25, 18, 72.0)
    assert tranche["alerte"] is True
    assert tranche["theme"] == {"nom": "arbitrage", "negatifs": 18, "sur": 18}
    assert {"arbitre", "penalty"} <= {terme["nom"] for terme in tranche["termes"]}
    assert tranche["noms"][0] == {
        "nom": "Vinicius", "type": "joueur", "commentaires": 18, "negatifs": 18
    }
    assert tranche["video"]["negatifs"] == 18


def test_pas_de_pic_sous_le_volume_minimum(client, dictionnaire):
    """Sous 20 commentaires sûrs par tranche, aucune tranche n'est jugée."""
    event_id = "pic-2026-12-05-aaa-ccc"
    seed(event_id, date(2026, 12, 5), [(20, "negatif", "arbitrage", "arbitre")] * 10)
    pic = client.get(f"/events/{event_id}/dashboard", headers=HEADERS).json()["pic"]
    assert pic["tranche"] is None


def test_le_gold_des_moments_ne_garde_aucun_texte(dictionnaire):
    """La table des moments ne garde que des mots, des paires de mots et des noms, jamais un texte."""
    event_id = "pic-2026-12-01-aaa-bbb"
    seed(event_id, date(2026, 12, 1), match_tendu())
    lignes = gold.read_gold(event_id)["moments"]
    textes = {texte.casefold() for _, _, _, texte in match_tendu()}
    assert lignes and all(ligne["nom"].count(" ") <= 1 for ligne in lignes)
    assert not textes & {ligne["nom"] for ligne in lignes}
    assert all(ligne["negatifs"] > 0 for ligne in lignes)


def test_saison_compare_les_matchs_et_suit_les_noms(client, dictionnaire):
    """La saison range les matchs par date et suit un joueur d'un match à l'autre."""
    seed("pic-2026-12-01-aaa-bbb", date(2026, 12, 1), match_tendu())
    seed(
        "pic-2026-12-06-aaa-ddd",
        date(2026, 12, 6),
        [(18, "positif", "joueurs", "Vini magnifique")] * 6 + [(18, "negatif", "arbitrage", "nul")] * 2,
    )
    saison = client.get("/saison", headers=HEADERS).json()
    ids = [match["id"] for match in saison["matchs"]]
    assert ids.index("pic-2026-12-01-aaa-bbb") < ids.index("pic-2026-12-06-aaa-ddd")
    second = next(m for m in saison["matchs"] if m["id"] == "pic-2026-12-06-aaa-ddd")
    assert (second["surs"], second["barometre"], second["part_negatif"]) == (8, 50.0, 25.0)
    vini = next(nom for nom in saison["noms"] if nom["nom"] == "Vinicius")
    assert vini["matchs"]["pic-2026-12-01-aaa-bbb"] == {"commentaires": 38, "negatifs": 18}
    assert vini["matchs"]["pic-2026-12-06-aaa-ddd"] == {"commentaires": 6, "negatifs": 0}
