"""Nettoyage des textes de commentaires, emojis conservés."""

import re

URL_RE = re.compile(r"https?://\S+")
SPACE_RE = re.compile(r"\s+")


def clean_text(text: str) -> str:
    """Retire les liens et les espaces en trop, sans toucher aux emojis."""
    without_links = URL_RE.sub(" ", text or "")
    return SPACE_RE.sub(" ", without_links).strip()
