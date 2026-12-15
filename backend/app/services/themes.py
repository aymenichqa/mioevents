"""Thèmes des commentaires, par similarité avec des descriptions multilingues.

Le modèle est un sentence-transformers multilingue léger. Les descriptions des
thèmes, le seuil et le nom du modèle sont dans ``app/core/themes.json``. Un
commentaire reçoit le thème le plus proche ; si la similarité reste sous le seuil,
il reçoit « autre ». Aucun thème n'est inventé : la liste est fermée.
"""

import argparse
import json
import random
from pathlib import Path

from app.core import config
from app.db.database import Comment, Session, database_name, init_db
from app.services import terms

THEMES_PATH = Path(__file__).resolve().parents[1] / "core" / "themes.json"
AUTRE = "autre"
EXEMPLES = 10
GRAINE = 2026

_modele = None


def load_config(path: Path = THEMES_PATH) -> dict:
    """Charge les descriptions, le seuil et le modèle du fichier de configuration."""
    return json.loads(path.read_text(encoding="utf-8"))


def langues(data: dict) -> list[str]:
    """Donne les langues des descriptions ; sans réglage, français et anglais."""
    return list(data.get("langues") or ["fr", "en"])


def descriptions(data: dict) -> tuple[list[str], list[str]]:
    """Donne la liste des clés de thèmes et les textes à comparer, langue par langue."""
    cles = list(data["themes"])
    textes = [
        data["themes"][cle][langue]
        for cle in cles
        for langue in langues(data)
    ]
    return cles, textes


def choose(similarites: list[float], seuil: float) -> int | None:
    """Choisit le thème le plus proche ; renvoie None sous le seuil."""
    if not similarites:
        return None
    index = max(range(len(similarites)), key=lambda position: similarites[position])
    if similarites[index] < seuil:
        return None
    return index


def best_by_theme(scores: list[float], cles: list[str]) -> list[float]:
    """Garde, pour chaque thème, la meilleure similarité entre ses descriptions."""
    if not cles:
        return []
    largeur = len(scores) // len(cles)
    par_theme = []
    for position in range(len(cles)):
        bloc = scores[largeur * position : largeur * position + largeur]
        par_theme.append(max(bloc) if bloc else 0.0)
    return par_theme


def model():
    """Charge le modèle une seule fois ; le téléchargement a lieu au premier appel."""
    global _modele
    if _modele is None:
        from sentence_transformers import SentenceTransformer

        _modele = SentenceTransformer(load_config()["modele"])
    return _modele


def embed(texts: list[str]) -> list[list[float]]:
    """Calcule des vecteurs normalisés ; la similarité devient un simple produit scalaire."""
    if not texts:
        return []
    vectors = model().encode(texts, normalize_embeddings=True, batch_size=32)
    return [list(map(float, vector)) for vector in vectors]


def dot(gauche: list[float], droite: list[float]) -> float:
    """Produit scalaire de deux vecteurs de même longueur."""
    return sum(a * b for a, b in zip(gauche, droite))


def theme_of(
    vecteur: list[float], references: list[list[float]], seuil: float, nombre_cles: int | None = None
) -> int | None:
    """Donne la position du thème d'un commentaire, ou None s'il reste incertain."""
    scores = [dot(vecteur, reference) for reference in references]
    largeur = len(references) // nombre_cles if nombre_cles else 2
    par_theme = [
        max(scores[position : position + largeur])
        for position in range(0, len(scores), largeur)
    ]
    return choose(par_theme, seuil)


def assign(session, event_id: str | None = None, recompute: bool = False) -> dict:
    """Écrit le thème des commentaires fr, en et ar, non répétitifs et analysés.

    Par défaut seuls les commentaires sans thème sont traités. ``recompute``
    recalcule aussi les autres. Les commentaires hors périmètre restent sans thème.
    """
    data = load_config()
    cles, textes = descriptions(data)
    references = embed(textes)
    query = session.query(Comment).filter(
        Comment.repetitif.is_(False),
        Comment.langue.in_(terms.LANGUES),
        Comment.sentiment.isnot(None),
    )
    if event_id:
        query = query.join(Comment.video).filter_by(event_id=event_id)
    if not recompute:
        query = query.filter(Comment.theme.is_(None))
    rows = query.order_by(Comment.published_at).all()
    comptes: dict[str, int] = {}
    for start in range(0, len(rows), 32):
        chunk = rows[start : start + 32]
        vecteurs = embed([row.texte for row in chunk])
        for row, vecteur in zip(chunk, vecteurs):
            position = theme_of(vecteur, references, data["seuil"], len(cles))
            row.theme = cles[position] if position is not None else AUTRE
            comptes[row.theme] = comptes.get(row.theme, 0) + 1
    return {"commentaires_themes": len(rows), "par_theme": comptes}


def summary(rows, seuil: float) -> dict:
    """Résume les thèmes des commentaires sûrs, avec la part d'« autre » et des exemples.

    Le ton par thème porte sur les commentaires sûrs, comme le reste du tableau de
    bord. Dix commentaires classés « autre » sont tirés au hasard, pour vérifier le
    classement à l'œil.
    """
    data = load_config()
    cles = list(data["themes"])
    surs = terms.kept_rows(rows, seuil)
    comptes = {cle: {"commentaires": 0, "positif": 0, "neutre": 0, "negatif": 0} for cle in cles}
    comptes[AUTRE] = {"commentaires": 0, "positif": 0, "neutre": 0, "negatif": 0}
    autres = []
    sans_theme = 0
    for row in surs:
        if row.theme not in comptes:
            sans_theme += 1
            continue
        comptes[row.theme]["commentaires"] += 1
        comptes[row.theme][row.sentiment] += 1
        if row.theme == AUTRE:
            autres.append({"id": row.id, "texte": row.texte})
    exemples = random.Random(GRAINE).sample(autres, min(EXEMPLES, len(autres)))
    total = len(surs)
    return {
        "modele": data["modele"],
        "licence": data["licence"],
        "seuil": data["seuil"],
        "themes": [
            {"cle": cle, **comptes[cle]}
            for cle in [*cles, AUTRE]
            if comptes[cle]["commentaires"] > 0
        ],
        "part_autre": round(100 * comptes[AUTRE]["commentaires"] / total, 1) if total else 0.0,
        "exemples_autre": exemples,
        "sans_theme": sans_theme,
        "calcule": total > 0 and sans_theme < total,
    }


def main() -> None:
    """Commande dédiée : python -m app.services.themes --evenement <id>."""
    parser = argparse.ArgumentParser(description="Classe les commentaires par thème.")
    parser.add_argument("--evenement", help="identifiant de l'événement")
    parser.add_argument(
        "--tout",
        action="store_true",
        help="recalcule aussi les commentaires déjà classés",
    )
    args = parser.parse_args()
    print(f"base : {database_name()}")
    init_db()
    with Session.begin() as session:
        result = assign(session, event_id=args.evenement, recompute=args.tout)
    print(result)


if __name__ == "__main__":
    main()
