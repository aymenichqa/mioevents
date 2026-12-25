"""Entités citées dans un événement : équipes, joueurs et entraîneurs.

Le dictionnaire vient d'un fichier de configuration, un par événement, dans
``app/core/entites`` : le nom de fichier est l'identifiant de l'événement.
Chaque entité a un nom affiché et une liste d'alias, par exemple
``{"Barcelone": ["Barça", "Barca"]}``. La recherche ignore la casse et les accents.
"""

import json
import re
import unicodedata
from pathlib import Path

from app.services import terms

ENTITES_DIR = Path(__file__).resolve().parents[1] / "core" / "entites"
TYPES = {
    "equipes": "équipe",
    "joueurs": "joueur",
    "entraineurs": "entraîneur",
}
# Un nom cité dans un seul ou deux commentaires ne dit rien : on affiche à partir de 3.
MINIMUM = 3
NOMS_AFFICHES = 12


def plain(text: str) -> str:
    """Passe un texte en minuscules sans accents, pour comparer les noms."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    without = "".join(char for char in decomposed if not unicodedata.combining(char))
    return without.casefold()


def load_entities(event_id: str, folder: Path | None = None) -> dict:
    """Charge le dictionnaire d'un événement ; un fichier absent donne un dictionnaire vide."""
    path = (folder or ENTITES_DIR) / f"{event_id}.json"
    if not path.exists():
        return {name: {} for name in TYPES}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {name: dict(data.get(name, {})) for name in TYPES}


def entity_index(entites: dict) -> list[tuple[str, str, re.Pattern]]:
    """Prépare, pour chaque nom et chaque alias, son type et son motif de recherche."""
    index = []
    for categorie, noms in entites.items():
        for nom, alias in noms.items():
            for forme in [nom, *alias]:
                forme = plain(forme).strip()
                if len(forme) < 3:
                    continue
                motif = re.compile(rf"(?<!\w){re.escape(forme)}(?!\w)")
                index.append((nom, TYPES.get(categorie, categorie), motif))
    return index


def find_entities(texte: str, index: list[tuple[str, str, re.Pattern]]) -> set[str]:
    """Donne les noms d'entités cités dans un texte, une fois par nom."""
    cible = plain(texte)
    return {nom for nom, _, motif in index if motif.search(cible)}


def count_entities(
    rows, seuil: float, event_id: str, folder: Path | None = None
) -> list[dict]:
    """Compte les commentaires sûrs qui citent chaque entité, et les négatifs.

    Seuls les commentaires analysés, sûrs et non répétitifs comptent, comme pour
    les termes. Chaque ligne donne le nom, le type, les commentaires et les négatifs.
    """
    index = entity_index(load_entities(event_id, folder))
    types = {nom: type_ for nom, type_, _ in index}
    compte: dict[str, tuple[int, int]] = {}
    for row in terms.kept_rows(rows, seuil):
        for nom in find_entities(row.texte, index):
            total, negatifs = compte.get(nom, (0, 0))
            compte[nom] = (total + 1, negatifs + (row.sentiment == "negatif"))
    return [
        {"nom": nom, "type": types[nom], "commentaires": total, "negatifs": negatifs}
        for nom, (total, negatifs) in compte.items()
    ]


def top_entities(rows, seuil: float, event_id: str, folder: Path | None = None) -> dict:
    """Classe les entités citées dans un ensemble de commentaires."""
    return rank_entities(count_entities(rows, seuil, event_id, folder), event_id, folder)


def rank_entities(lignes: list[dict], event_id: str, folder: Path | None = None) -> dict:
    """Classe les entités ; une entité s'affiche à partir de ``MINIMUM`` commentaires."""
    entites = load_entities(event_id, folder)
    liste = [dict(ligne) for ligne in lignes if ligne["commentaires"] >= MINIMUM]
    liste.sort(key=lambda item: (-item["commentaires"], -item["negatifs"], item["nom"]))
    return {
        "liste": liste[:NOMS_AFFICHES],
        "minimum": MINIMUM,
        "fichier": f"{event_id}.json",
        "renseigne": any(entites.values()),
    }
