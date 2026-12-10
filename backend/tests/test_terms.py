"""Tests des termes fréquents, calculés avec la bibliothèque standard seule."""

from types import SimpleNamespace as Row

from app.services import terms


def row(texte, sentiment="neutre", score=0.9, langue="fr", repetitif=False):
    """Fabrication d'un faux commentaire pour les tests."""
    return Row(
        texte=texte,
        sentiment=sentiment,
        sentiment_score=score,
        langue=langue,
        repetitif=repetitif,
    )


def test_mots_vides_et_decoupage():
    """Les mots vides viennent du fichier de configuration et le découpage garde les accents."""
    stop = terms.load_stopwords()
    assert {"les", "the"} <= stop
    assert terms.words_of("L'arbitre a été NUL, @marc http://x.co 3 fois") == [
        "l",
        "arbitre",
        "a",
        "été",
        "nul",
        "fois",
    ]


def test_termes_frequents_et_associes_au_negatif():
    """Les occurrences comptent un commentaire une fois, et l'incertain ne compte pas."""
    rows = [
        row("L'arbitre est contre nous", "negatif"),
        row("arbitre vraiment mauvais", "negatif"),
        row("arbitre arbitre arbitre", "negatif"),
        row("Arbitre, s'il te plaît", "negatif"),
        row("arbitre correct", "neutre"),
        row("arbitre honteux", "negatif", 0.20),
        row("real madrid ce soir", "neutre"),
        row("le real madrid encore", "neutre"),
        row("real madrid the best", "neutre", langue="en"),
        row("barcelone au sol", "neutre"),
        row("barcelone le club", "neutre"),
        row("barcelone encore", "neutre"),
        row("les the of and", "neutre"),
        row("arbitre nul", "negatif", repetitif=True),
    ]
    result = terms.top_terms(rows, 0.55)
    frequents = {item["terme"]: item for item in result["frequents"]}

    assert frequents["arbitre"]["occurrences"] == 5
    assert frequents["arbitre"]["part_negatif"] == 80.0
    assert frequents["real madrid"]["occurrences"] == 3
    assert frequents["barcelone"]["occurrences"] == 3
    assert "les" not in frequents and "the" not in frequents
    assert result["negatifs"] == [
        {"terme": "arbitre", "occurrences": 5, "part_negatif": 80.0}
    ]
    assert result["minimum"] == 3
    assert result["minimum_negatif"] == 5


def test_sans_terme_utile():
    """Un texte fait de mots vides ne donne aucun terme."""
    assert terms.top_terms([row("le la les the and")], 0.55)["frequents"] == []
