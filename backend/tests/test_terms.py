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
    assert {"les", "the", "في"} <= stop
    assert terms.words_of("L'arbitre a été NUL, @marc http://x.co 3 fois") == [
        "l",
        "arbitre",
        "a",
        "été",
        "nul",
        "fois",
    ]


def test_cinq_commentaires_minimum_avec_negatifs():
    """Un terme s'affiche à partir de 5 commentaires, avec son nombre de négatifs."""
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
        row("real madrid et encore real madrid", "negatif"),
        row("real madrid au sol", "neutre"),
        row("barcelone au sol", "neutre"),
        row("barcelone le club", "neutre"),
        row("barcelone encore", "neutre"),
        row("les the of and", "neutre"),
        row("arbitre nul", "negatif", repetitif=True),
    ]
    result = terms.top_terms(rows, 0.55)
    frequents = {item["terme"]: item for item in result["frequents"]}

    # Cinq commentaires sûrs citent l'arbitre, dont quatre négatifs.
    assert frequents["arbitre"] == {"terme": "arbitre", "commentaires": 5, "negatifs": 4}
    # Quatre commentaires seulement citent Barcelone : sous le minimum.
    assert "barcelone" not in frequents
    # L'expression de deux mots voisins suit la même règle.
    assert frequents["real madrid"] == {
        "terme": "real madrid",
        "commentaires": 5,
        "negatifs": 1,
    }
    assert "les" not in frequents and "the" not in frequents
    associes = {item["terme"]: item for item in result["negatifs"]}
    assert result["negatifs"][0] == {"terme": "arbitre", "commentaires": 5, "negatifs": 4}
    assert associes["real madrid"] == {
        "terme": "real madrid",
        "commentaires": 5,
        "negatifs": 1,
    }
    assert result["minimum"] == 5
    assert "part_negatif" not in result["frequents"][0]


def test_sans_terme_utile():
    """Un texte fait de mots vides ne donne aucun terme."""
    assert terms.top_terms([row("le la les the and")], 0.55)["frequents"] == []
