"""Tests de l'outil d'entraînement : séparation, garde-fou, refus et registre."""

import json

import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.main import app
from app.modele import entrainer
from app.modele.mesures import fautes_graves

HEADERS = {"x-api-key": "test-cle"}


def lignes(nombre: int) -> list[dict]:
    """Lignes annotées réparties sur les trois langues et les trois tons."""
    return [
        {
            "id": f"ent-{index}",
            "texte": f"texte {index}",
            "langue": ("fr", "en", "ar")[index % 3],
            "ton": ("positif", "neutre", "negatif")[(index // 3) % 3],
            "evenement": "match",
        }
        for index in range(nombre)
    ]


def test_separation_stable_et_stratifiee():
    """La validation prend la même part de chaque langue et de chaque ton, sans recouvrement."""
    entrainement, validation = entrainer.separer(lignes(180))
    assert len(validation) == 27
    assert not {l["id"] for l in entrainement} & {l["id"] for l in validation}
    assert entrainer.separer(lignes(180)) == (entrainement, validation)
    for langue in ("fr", "en", "ar"):
        for ton in ("positif", "neutre", "negatif"):
            assert entrainer.repartition(validation)[langue][ton] == 3


def test_fautes_graves():
    """Seules les inversions positif et négatif sont des fautes graves."""
    paires = [("positif", "negatif"), ("negatif", "positif"), ("neutre", "positif"), ("positif", "positif")]
    assert fautes_graves(paires) == 50.0
    assert fautes_graves([]) == 0.0


def mesure(macro, graves, par_langue=None):
    """Une mesure minimale pour le garde-fou."""
    return {"macro_f1": macro, "fautes_graves": graves, "par_langue": par_langue or {}}


def test_garde_fou():
    """Le candidat passe s'il fait moins de fautes graves sans perdre en Macro-F1."""
    actuel = mesure(0.58, 11.7, {"fr": {"fautes_graves": 20.0}})
    assert entrainer.decider(actuel, mesure(0.65, 6.0, {"fr": {"fautes_graves": 10.0}}))["accepte"]
    refus = entrainer.decider(actuel, mesure(0.55, 12.0, {"fr": {"fautes_graves": 25.0}}))
    assert not refus["accepte"]
    assert len(refus["raisons"]) == 3


def test_refus_sous_le_minimum(monkeypatch, tmp_path):
    """Sans assez d'annotations, l'entraînement refuse avant de charger un modèle."""
    monkeypatch.setattr(config, "MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(entrainer.annotation, "jeu_retenu", lambda session: lignes(10))
    monkeypatch.setattr(entrainer, "jeu_de_test", lambda session: [])
    with pytest.raises(SystemExit, match="il en faut au moins 300"):
        entrainer.lancer("essai", "base", 1, 2e-5, 8, 300)


def test_refus_si_le_test_fuit(monkeypatch, tmp_path):
    """Un commentaire du jeu de test dans l'entraînement bloque tout."""
    monkeypatch.setattr(config, "MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(entrainer.annotation, "jeu_retenu", lambda session: lignes(10))
    monkeypatch.setattr(entrainer, "jeu_de_test", lambda session: [{"id": "ent-3"}])
    with pytest.raises(SystemExit, match="jeu de test"):
        entrainer.lancer("essai", "base", 1, 2e-5, 8, 5)


def test_registre_visible(monkeypatch, tmp_path):
    """Le registre est lu par l'API, du plus récent au plus ancien."""
    monkeypatch.setattr(config, "MODELS_DIR", str(tmp_path))
    fiche = {
        "version": "mio-v1",
        "cree_le": "2026-12-20T10:00:00+00:00",
        "base": "base",
        "test_v1": {"actuel": mesure(0.58, 11.7), "candidat": mesure(0.66, 5.0)},
        "decision": {"accepte": True, "raisons": []},
    }
    entrainer.inscrire(fiche)
    entrainer.inscrire({**fiche, "version": "mio-v2"})
    with TestClient(app) as client:
        corps = client.get("/modeles", headers=HEADERS).json()
    assert corps["actif"] == config.SENTIMENT_MODEL
    assert [item["version"] for item in corps["registre"]] == ["mio-v2", "mio-v1"]
    assert corps["registre"][0]["test_v1"]["candidat"]["fautes_graves"] == 5.0
    assert json.loads((tmp_path / "registre.json").read_text(encoding="utf-8"))
