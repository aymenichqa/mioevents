"""Termes les plus fréquents des commentaires, avec la bibliothèque standard seule."""

import json
import re
from collections import Counter
from pathlib import Path

STOPWORDS_PATH = Path(__file__).resolve().parents[1] / "core" / "stopwords.json"
MOT_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
LIEN_RE = re.compile(r"https?://\S+")
MENTION_RE = re.compile(r"@\w+")
LANGUES = ("fr", "en")
SENTIMENTS = ("positif", "neutre", "negatif")
TERMES_AFFICHES = 15
TERMES_NEGATIFS = 8
MINIMUM = 3
MINIMUM_NEGATIF = 5


def load_stopwords(path: Path = STOPWORDS_PATH) -> set[str]:
    """Charge les mots vides français et anglais du fichier de configuration."""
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
    """Garde les commentaires analysés et sûrs : français ou anglais, non répétitifs."""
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


def top_terms(rows, seuil: float) -> dict:
    """Classe les termes fréquents et ceux qui reviennent le plus dans le négatif.

    Une occurrence compte un commentaire qui contient le terme, une seule fois.
    La part de négatif est le nombre de commentaires négatifs qui contiennent le
    terme, divisé par les commentaires sûrs qui le contiennent.
    """
    stopwords = load_stopwords()
    occurrences: Counter = Counter()
    surs: Counter = Counter()
    negatifs: Counter = Counter()
    for row in kept_rows(rows, seuil):
        terms = terms_of(row.texte, stopwords)
        occurrences.update(terms)
        surs.update(terms)
        if row.sentiment == "negatif":
            negatifs.update(terms)

    def part(terme: str) -> float:
        if not surs[terme]:
            return 0.0
        return round(100 * negatifs[terme] / surs[terme], 1)

    frequents = [
        {"terme": terme, "occurrences": nombre, "part_negatif": part(terme)}
        for terme, nombre in sorted(
            occurrences.items(), key=lambda item: (-item[1], item[0])
        )
        if nombre >= MINIMUM
    ][:TERMES_AFFICHES]
    associes = [
        {"terme": terme, "occurrences": nombre, "part_negatif": part(terme)}
        for terme, nombre in sorted(
            occurrences.items(), key=lambda item: (-part(item[0]), -item[1], item[0])
        )
        if nombre >= MINIMUM_NEGATIF
    ][:TERMES_NEGATIFS]
    return {
        "frequents": frequents,
        "negatifs": associes,
        "minimum": MINIMUM,
        "minimum_negatif": MINIMUM_NEGATIF,
    }
