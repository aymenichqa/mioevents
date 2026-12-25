"""Tests du Laboratoire : un texte traverse chaque étape, sans rien écrire."""

import pytest
from fastapi.testclient import TestClient

from app.db.database import Comment, Session
from app.main import app
from app.services import laboratoire, sentiment, themes

HEADERS = {"x-api-key": "test-cle"}


@pytest.fixture
def client(monkeypatch):
    """Client de test avec de faux modèles : rien n'est téléchargé."""

    def faux_classifieur(textes, top_k=None):
        """Négatif sûr si le texte parle de l'arbitre, sinon positif hésitant."""
        sortie = []
        for texte in textes:
            if "arbitre" in texte:
                scores = {"negative": 0.91, "neutral": 0.06, "positive": 0.03}
            else:
                scores = {"negative": 0.2, "neutral": 0.3, "positive": 0.5}
            sortie.append([{"label": cle, "score": val} for cle, val in scores.items()])
        return sortie

    def faux_vecteurs(textes):
        """Vecteur 1 sur l'axe de l'arbitrage pour les textes qui en parlent."""
        return [[1.0, 0.0] if "arbitr" in t or "referee" in t else [0.0, 1.0] for t in textes]

    monkeypatch.setattr(sentiment, "classifier", lambda: faux_classifieur)
    monkeypatch.setattr(themes, "embed", faux_vecteurs)
    monkeypatch.setattr(laboratoire, "_references", None)
    with TestClient(app) as test_client:
        yield test_client


def test_chaque_etape_est_detaillee(client):
    """Langue, trois scores, classe, similarité par thème et termes."""
    texte = "L'arbitre a volé le match, honteux https://exemple.com"
    reponse = client.post("/lab", headers=HEADERS, json={"texte": texte})
    assert reponse.status_code == 200
    resultat = reponse.json()
    assert "https" not in resultat["texte"]
    assert resultat["langue"] == "fr"
    assert resultat["ton"]["choisi"] == "negatif"
    assert resultat["ton"]["scores"] == {"negatif": 0.91, "neutre": 0.06, "positif": 0.03}
    assert resultat["classe"] == "negatif"
    assert resultat["themes"]["choisi"] == "arbitrage"
    assert set(resultat["themes"]["similarites"]) == set(themes.load_config()["themes"])
    assert "honteux" in resultat["termes"]


def test_score_sous_le_seuil_donne_incertain(client):
    """Un ton à 0,50 reste sous le seuil de 0,55 : le commentaire est incertain."""
    resultat = client.post("/lab", headers=HEADERS, json={"texte": "le match était correct je pense"}).json()
    assert resultat["ton"]["choisi"] == "positif"
    assert resultat["classe"] == "incertain"


def test_hors_perimetre_sans_modele(client):
    """Une langue non couverte s'arrête avant le modèle de ton."""
    resultat = client.post("/lab", headers=HEADERS, json={"texte": "Что за матч"}).json()
    assert resultat["classe"] == "hors_perimetre"
    assert resultat["ton"] is None and resultat["themes"] is None


def test_rien_n_est_ecrit_et_texte_borne(client):
    """Le Laboratoire n'écrit aucun commentaire ; un texte vide ou trop long est refusé."""
    with Session() as session:
        avant = session.query(Comment).count()
    client.post("/lab", headers=HEADERS, json={"texte": "arbitre nul"})
    with Session() as session:
        assert session.query(Comment).count() == avant
    assert client.post("/lab", headers=HEADERS, json={"texte": ""}).status_code == 422
    assert client.post("/lab", headers=HEADERS, json={"texte": "   "}).status_code == 422
    assert client.post("/lab", headers=HEADERS, json={"texte": "a" * 1001}).status_code == 422
    assert client.post("/lab", json={"texte": "arbitre"}).status_code == 401
