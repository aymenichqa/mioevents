"""Détection simple de la langue : fr, en ou autre."""

import re

FR_WORDS = {
    "le", "la", "les", "un", "une", "des", "et", "est", "ce", "cette",
    "pas", "pour", "avec", "sur", "dans", "que", "qui", "plus", "match",
    "équipe", "arbitre", "coach", "joueur", "joueurs", "trop", "très",
    "bien", "mais", "nous", "vous", "ils", "elle", "au", "aux",
    "a", "on", "mon", "ton", "son", "je", "tu", "il", "elle",
}
EN_WORDS = {
    "the", "an", "and", "is", "was", "this", "that", "not", "for",
    "with", "in", "of", "to", "it", "they", "we", "you", "game",
    "team", "referee", "coach", "player", "players", "too", "very",
    "good", "but", "our", "their", "was", "have",
}
WORD_RE = re.compile(r"[a-zàâçéèêëîïôûùüÿñæœ']+")


def detect_language(text: str) -> str:
    """Choisit fr, en ou autre avec un petit jeu de mots fréquents."""
    words = WORD_RE.findall((text or "").lower())
    french = sum(word in FR_WORDS for word in words)
    english = sum(word in EN_WORDS for word in words)
    if french == 0 and english == 0:
        return "autre"
    if french == english:
        return "autre"
    return "fr" if french > english else "en"
