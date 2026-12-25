"""Laboratoire : un commentaire tapé à la main traverse chaque étape de l'analyse.

Rien n'est écrit, ni en base ni dans le datalake : le texte sert à la réponse,
puis il est oublié. Les étapes sont celles du pipeline, dans le même ordre :
nettoyage, langue, ton avec ses trois scores, thème avec la similarité à chaque
thème, puis les termes que le tableau de bord compterait.
"""

from app.core import config
from app.services import language, sentiment, terms, text, themes

TAILLE_MAX = 1000

_references: tuple[list[str], list[list[float]]] | None = None


def references() -> tuple[list[str], list[list[float]]]:
    """Clés et vecteurs des descriptions de thèmes, calculés une seule fois."""
    global _references
    if _references is None:
        cles, textes = themes.descriptions(themes.load_config())
        _references = (cles, themes.embed(textes))
    return _references


def scores_de_ton(texte: str) -> dict[str, float]:
    """Les trois scores du modèle de ton : négatif, neutre et positif."""
    sortie = sentiment.classifier()([texte], top_k=None)[0]
    scores = {"negatif": 0.0, "neutre": 0.0, "positif": 0.0}
    for item in sortie:
        scores[sentiment.normalize_label(item["label"])] = round(float(item["score"]), 4)
    return scores


def analyser(brut: str) -> dict:
    """Analyse un texte étape par étape et renvoie le détail de chacune."""
    nettoye = text.clean_text(brut)
    langue = language.detect_language(nettoye)
    resultat = {
        "texte": nettoye,
        "langue": langue,
        "seuil_confiance": config.SEUIL_CONFIANCE,
        "modele_ton": config.SENTIMENT_MODEL,
        "ton": None,
        "themes": None,
        "termes": sorted(terms.terms_of(nettoye, terms.load_stopwords())),
    }
    if langue not in sentiment.LANGUES:
        resultat["classe"] = "hors_perimetre"
        return resultat

    scores = scores_de_ton(nettoye)
    ton = max(scores, key=scores.get)
    resultat["ton"] = {"choisi": ton, "scores": scores}
    resultat["classe"] = "incertain" if scores[ton] < config.SEUIL_CONFIANCE else ton

    reglage = themes.load_config()
    cles, vecteurs = references()
    vecteur = themes.embed([nettoye])[0]
    par_theme = themes.best_by_theme([themes.dot(vecteur, ref) for ref in vecteurs], cles)
    position = themes.choose(par_theme, reglage["seuil"])
    resultat["themes"] = {
        "choisi": cles[position] if position is not None else themes.AUTRE,
        "seuil": reglage["seuil"],
        "modele": reglage["modele"],
        "similarites": {cle: round(score, 4) for cle, score in zip(cles, par_theme)},
    }
    return resultat
