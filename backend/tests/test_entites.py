"""Tests du dictionnaire d'entités par événement."""

import json
from pathlib import Path
from types import SimpleNamespace as Row

from app.services import entites


def row(texte, sentiment="neutre", score=0.9, langue="fr", repetitif=False):
    """Fabrication d'un faux commentaire pour les tests."""
    return Row(
        texte=texte,
        sentiment=sentiment,
        sentiment_score=score,
        langue=langue,
        repetitif=repetitif,
    )


def ecrire(folder: Path, event_id: str, data: dict) -> None:
    """Écrit un dictionnaire d'entités de test."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{event_id}.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def test_recherche_sans_casse_ni_accents():
    """Un nom se trouve avec ou sans accent, en minuscules, mais pas dans un autre mot."""
    entites.ENTITES_DIR = entites.ENTITES_DIR
    index = entites.entity_index(
        {"joueurs": {"Karim Adeyemi": ["Adeyemi"]}, "equipes": {"Barcelone": ["Barça"]}}
    )
    assert entites.find_entities("ADEYEMI est nul", index) == {"Karim Adeyemi"}
    assert entites.find_entities("visca barca", index) == {"Barcelone"}
    assert entites.find_entities("le barcelonais parle", index) == set()


def test_comptage_et_minimum(tmp_path):
    """Une entité s'affiche à partir de 3 commentaires sûrs, avec son nombre de négatifs."""
    event_id = "ent-2026-12-08-aaa-bbb"
    ecrire(
        tmp_path,
        event_id,
        {
            "equipes": {"Barcelone": ["Barça", "Barca"]},
            "joueurs": {"Lamine Yamal": ["Yamal"]},
            "entraineurs": {},
        },
    )
    rows = [
        row("Le Barça joue bien", "positif"),
        row("barca au sol", "negatif"),
        row("BARÇA encore", "negatif"),
        row("Yamal très fort", "positif"),
        row("yamal rate tout", "negatif", 0.10),
        row("barca barca", "neutre", repetitif=True),
        row("rien à dire", "neutre"),
    ]
    result = entites.top_entities(rows, 0.55, event_id, tmp_path)
    assert result["liste"] == [
        {"nom": "Barcelone", "type": "équipe", "commentaires": 3, "negatifs": 2},
    ]
    assert result["minimum"] == 3
    assert result["renseigne"] is True


def test_evenement_sans_fichier(tmp_path):
    """Sans fichier de configuration, la liste est vide et le panneau le sait."""
    result = entites.top_entities([row("Le Barça gagne")], 0.55, "inconnu", tmp_path)
    assert result["liste"] == []
    assert result["renseigne"] is False
