"""Tests des mesures d'évaluation, calculées à la main."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evaluation"))

import baseline  # noqa: E402
from metriques import cohen_kappa, courbe_confiance, macro_f1  # noqa: E402


def test_macro_f1_parfait_et_moyen():
    """Un accord parfait donne 1 ; un désaccord complet donne 0."""
    parfait = [("positif", "positif"), ("negatif", "negatif"), ("neutre", "neutre")]
    assert macro_f1(parfait) == 1.0
    oppose = [("positif", "negatif"), ("negatif", "positif")]
    assert macro_f1(oppose) == 0.0
    assert macro_f1([]) == 0.0


def test_accord_de_cohen():
    """Deux annotateurs identiques sont à 1 ; un désaccord total est négatif ou nul."""
    assert cohen_kappa([("positif", "positif"), ("negatif", "negatif")]) == 1.0
    assert cohen_kappa([("positif", "negatif"), ("negatif", "positif")]) < 0


def test_courbe_de_confiance():
    """Un seuil plus haut garde moins de commentaires et peut gagner en précision."""
    triplets = [
        ("positif", "positif", 0.95),
        ("negatif", "negatif", 0.80),
        ("neutre", "positif", 0.60),
        ("negatif", "positif", 0.45),
    ]
    lignes = courbe_confiance(triplets, [0.50, 0.90])
    assert lignes[0] == {"seuil": 0.5, "commentaires": 3, "precision": 0.667, "couverture": 75.0}
    assert lignes[1] == {"seuil": 0.9, "commentaires": 1, "precision": 1.0, "couverture": 25.0}


def test_baseline_lexique_et_emojis():
    """La baseline lit les mots et les emojis, et donne neutre sans indice."""
    assert baseline.predict("Bravo, super match 🔥") == "positif"
    assert baseline.predict("L'arbitre est nul, honteux") == "negatif"
    assert baseline.predict("Le match commence à 21 heures") == "neutre"
    assert baseline.predict("Merci mais mauvais") == "neutre"
