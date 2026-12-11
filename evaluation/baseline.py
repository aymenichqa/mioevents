"""Baseline sans modèle : un lexique de mots et d'emojis, positif ou négatif.

Elle sert de point de comparaison : si le modèle ne fait pas mieux que ce lexique,
il n'apporte rien. Le score est le nombre de mots positifs moins le nombre de mots
négatifs ; zéro donne « neutre ».
"""

import re

POSITIFS = {
    "bien", "bon", "bonne", "super", "genial", "génial", "magnifique", "merci",
    "bravo", "top", "fort", "forte", "beau", "belle", "victoire", "respect",
    "incroyable", "parfait", "excellent", "meilleur", "aime", "adore", "félicitations",
    "good", "great", "best", "love", "amazing", "nice", "thanks", "thank", "beautiful",
    "win", "won", "excellent", "perfect", "strong", "wonderful", "goat",
}
NEGATIFS = {
    "nul", "nulle", "mauvais", "mauvaise", "honte", "honteux", "scandale",
    "scandaleux", "pire", "decu", "déçu", "decevant", "décevant", "catastrophe",
    "vole", "volé", "corruption", "incompetent", "incompétent", "ridicule",
    "degueulasse", "dégueulasse", "chier", "merde", "faux", "triste", "penible",
    "pénible", "ennuyeux", "erreur", "faute",
    "bad", "worst", "awful", "terrible", "shit", "hate", "boring", "trash",
    "robbed", "corrupt", "joke", "disaster", "pathetic", "sad", "wrong", "error",
}
EMOJIS_POSITIFS = "😀😁😂😃😄😅😆😍🥰😘❤♥🔥👍💪🙌👏✅🎉🏆⚽"
EMOJIS_NEGATIFS = "👎💩😡🤬😠😤🤮😞😔🙄🤡❌"
MOT_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def score(text: str) -> int:
    """Compte les mots et emojis positifs, puis retire les négatifs."""
    lowered = (text or "").casefold()
    mots = MOT_RE.findall(lowered)
    total = sum(1 for mot in mots if mot in POSITIFS)
    total -= sum(1 for mot in mots if mot in NEGATIFS)
    total += sum(1 for char in text or "" if char in EMOJIS_POSITIFS)
    total -= sum(1 for char in text or "" if char in EMOJIS_NEGATIFS)
    return total


def predict(text: str) -> str:
    """Donne le ton de la baseline : positif, négatif, ou neutre à zéro."""
    total = score(text)
    if total > 0:
        return "positif"
    if total < 0:
        return "negatif"
    return "neutre"
