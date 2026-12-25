"""Termes fréquents des commentaires, avec la bibliothèque standard seule."""

import json
import re
from collections import Counter
from pathlib import Path

STOPWORDS_PATH = Path(__file__).resolve().parents[1] / "core" / "stopwords.json"
MOT_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
LIEN_RE = re.compile(r"https?://\S+")
MENTION_RE = re.compile(r"@\w+")
LANGUES = ("fr", "en", "ar")
SENTIMENTS = ("positif", "neutre", "negatif")
TERMES_AFFICHES = 15
TERMES_NEGATIFS = 8
MINIMUM = 5


def load_stopwords(path: Path = STOPWORDS_PATH) -> set[str]:
    """Charge les mots vides du fichier de configuration, toutes langues."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {mot.casefold() for mots in data.values() for mot in mots}


def words_of(text: str) -> list[str]:
    """Découpe un texte en mots minuscules, sans lien, mention ni chiffre."""
    cleaned = MENTION_RE.sub(" ", LIEN_RE.sub(" ", text or ""))
    return [mot.casefold() for mot in MOT_RE.findall(cleaned)]


def terms_of(text: str, stopwords: set[str]) -> set[str]:
    """Donne les mots utiles d'un commentaire, et les couples de mots voisins."""
    mots = words_of(text)
    gardes = [mot for mot in mots if len(mot) > 1 and mot not in stopwords]
    terms = set(gardes)
    for gauche, droite in zip(mots, mots[1:]):
        if len(gauche) > 1 and len(droite) > 1:
            if gauche not in stopwords and droite not in stopwords:
                terms.add(f"{gauche} {droite}")
    return terms


def kept_rows(rows, seuil: float) -> list:
    """Garde les commentaires analysés et sûrs : fr, en ou ar, non répétitifs."""
    kept = []
    for row in rows:
        if row.repetitif or row.langue not in LANGUES:
            continue
        if row.sentiment not in SENTIMENTS:
            continue
        score = row.sentiment_score
        if score is not None and score < seuil:
            continue
        kept.append(row)
    return kept


def count_terms(rows, seuil: float) -> tuple[Counter, Counter]:
    """Compte, pour chaque terme, les commentaires sûrs qui le contiennent et les négatifs.

    Une occurrence est un commentaire qui contient le terme, une seule fois.
    """
    stopwords = load_stopwords()
    commentaires: Counter = Counter()
    negatifs: Counter = Counter()
    for row in kept_rows(rows, seuil):
        terms = terms_of(row.texte, stopwords)
        commentaires.update(terms)
        if row.sentiment == "negatif":
            negatifs.update(terms)
    return commentaires, negatifs


def top_terms(rows, seuil: float) -> dict:
    """Classe les termes fréquents d'un ensemble de commentaires."""
    return rank_terms(*count_terms(rows, seuil))


def rank_terms(commentaires: Counter, negatifs: Counter) -> dict:
    """Classe les termes fréquents et ceux qui reviennent le plus dans le négatif.

    Un terme n'est affiché qu'à partir de ``MINIMUM`` commentaires.
    Chaque terme donne son nombre de commentaires et son nombre de commentaires
    négatifs : l'interface affiche « 4 sur 5 », jamais un pourcentage seul.
    """

    def ligne(terme: str) -> dict:
        """Présente un terme avec son nombre de commentaires et de négatifs."""
        return {
            "terme": terme,
            "commentaires": commentaires[terme],
            "negatifs": negatifs[terme],
        }

    frequents = [
        ligne(terme)
        for terme, _ in sorted(commentaires.items(), key=lambda item: (-item[1], item[0]))
        if commentaires[terme] >= MINIMUM
    ][:TERMES_AFFICHES]
    associes = [
        ligne(terme)
        for terme, _ in sorted(
            commentaires.items(), key=lambda item: (-negatifs[item[0]], -item[1], item[0])
        )
        if commentaires[terme] >= MINIMUM and negatifs[terme] > 0
    ][:TERMES_NEGATIFS]
    return {"frequents": frequents, "negatifs": associes, "minimum": MINIMUM}
