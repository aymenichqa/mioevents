"""Exploration des sujets : groupes de commentaires voisins par le sens.

Le script encode les commentaires analysés et non répétitifs avec le modèle de
thèmes déjà installé, puis les regroupe avec KMeans. Le nombre de groupes va de
6 à 10. On garde celui dont le score de silhouette est le plus haut : la
silhouette compare la distance moyenne d'un commentaire à son groupe et sa
distance au groupe voisin le plus proche, entre -1 et 1. Plus elle est haute,
mieux les groupes sont séparés.

Rien n'est écrit en base. Le résultat va dans deux fichiers Markdown :
- le document de docs/, avec la taille de chaque groupe, son ton moyen et son
  thème dominant, sans aucun texte de commentaire ;
- le document détaillé sous data/ (ignoré par Git), avec les termes
  caractéristiques et cinq commentaires représentatifs, sans nom d'auteur.

    python -m app.services.sujets --evenement <id> --sortie <fichier.md> --detail <fichier.md>
"""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from app.core import config
from app.db.database import Comment, Event, Session, init_db
from app.services import terms, themes
from app.services.sentiment import LANGUES

K_MIN, K_MAX = 6, 10
GRAINE = 2026
EXEMPLES = 5
TERMES = 8
TONS = {"positif": 1.0, "neutre": 0.0, "negatif": -1.0}


def rows_of(session, event_id: str) -> list[Comment]:
    """Lit les commentaires analysés et non répétitifs d'un événement."""
    return (
        session.query(Comment)
        .join(Comment.video)
        .filter_by(event_id=event_id)
        .filter(
            Comment.repetitif.is_(False),
            Comment.langue.in_(LANGUES),
            Comment.sentiment.isnot(None),
        )
        .order_by(Comment.published_at)
        .all()
    )


def choisir_k(vecteurs: list[list[float]]) -> tuple[int, dict[int, float], object]:
    """Choisit k entre 6 et 10 par la silhouette la plus haute.

    En cas d'égalité, le plus petit k gagne : il donne des groupes plus lisibles.
    """
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    scores: dict[int, float] = {}
    modeles = {}
    for k in range(K_MIN, K_MAX + 1):
        modele = KMeans(n_clusters=k, n_init=10, random_state=GRAINE)
        labels = modele.fit_predict(vecteurs)
        scores[k] = float(silhouette_score(vecteurs, labels))
        modeles[k] = modele
    meilleur = max(scores, key=lambda k: (scores[k], -k))
    return meilleur, scores, modeles[meilleur]


def ton_moyen(rows: list[Comment]) -> dict:
    """Donne le ton moyen et la répartition des tons d'un groupe."""
    total = len(rows)
    moyenne = sum(TONS.get(row.sentiment, 0.0) for row in rows) / total if total else 0.0
    comptes = Counter(row.sentiment for row in rows)
    return {
        "moyenne": moyenne,
        "positif": comptes["positif"],
        "neutre": comptes["neutre"],
        "negatif": comptes["negatif"],
    }


def caracteristiques(
    textes_groupe: list[str], textes_tous: list[str], stopwords: set[str]
) -> list[tuple[str, int, float]]:
    """Termes surreprésentés dans un groupe, comparés au corpus entier.

    Le score est la part du terme dans le groupe divisée par sa part dans tout
    le corpus. Un terme vu moins de trois fois dans le groupe est ignoré.
    """
    groupe: Counter = Counter()
    tous: Counter = Counter()
    for texte in textes_groupe:
        groupe.update(terms.terms_of(texte, stopwords))
    for texte in textes_tous:
        tous.update(terms.terms_of(texte, stopwords))
    taille_groupe, taille_totale = len(textes_groupe), len(textes_tous)
    scores = []
    for terme, compte in groupe.items():
        if compte < 3:
            continue
        lift = (compte / taille_groupe) / (tous[terme] / taille_totale)
        scores.append((terme, compte, lift))
    scores.sort(key=lambda item: (-item[2], -item[1], item[0]))
    return scores[:TERMES]


def rediger(
    event_id: str,
    rows: list[Comment],
    vecteurs: list[list[float]],
    k: int,
    scores: dict[int, float],
    modele,
    detail: bool = False,
) -> str:
    """Écrit le document Markdown de l'exploration, à partir des groupes calculés.

    Sans ``detail``, le document ne contient aucun texte de commentaire. Avec
    ``detail``, chaque groupe ajoute ses termes caractéristiques et cinq
    commentaires représentatifs : ce document va sous data/, hors Git.
    """
    import math

    stopwords = terms.load_stopwords()
    textes = [row.texte for row in rows]
    vecteurs = np.array(vecteurs)
    labels = modele.labels_
    centres = modele.cluster_centers_
    lignes = [
        "# Exploration des sujets",
        "",
        "Groupes de commentaires voisins par le sens, calculés sur les commentaires "
        "analysés et non répétitifs d'un événement. Aucun nom d'auteur n'est utilisé.",
        "",
        f"- Événement : `{event_id}`",
        f"- Commentaires encodés : {len(rows)}",
        f"- Modèle d'encodage : `{themes.load_config()['modele']}` "
        f"(licence {themes.load_config()['licence']})",
        f"- Regroupement : KMeans, graine {GRAINE}, k choisi par la silhouette",
        f"- k retenu : {k}",
        "",
        "## Choix de k",
        "",
        "| k | Silhouette |",
        "| --- | --- |",
    ]
    for valeur in sorted(scores):
        marque = " **(retenu)**" if valeur == k else ""
        lignes.append(f"| {valeur} | {scores[valeur]:.3f}{marque} |")
    lignes += [
        "",
        "La silhouette mesure la cohésion d'un groupe et sa séparation avec le "
        "groupe voisin le plus proche. On garde le k le plus haut ; à égalité, le "
        "plus petit k, plus lisible.",
        "",
        "## Groupes",
        "",
    ]
    for numero in range(k):
        indices = [position for position in range(len(rows)) if labels[position] == numero]
        membres = [rows[position] for position in indices]
        ton = ton_moyen(membres)
        theme_compte = Counter(row.theme for row in membres if row.theme)
        dominant, part_dominant = ("aucun", 0.0)
        if theme_compte:
            dominant, compte = theme_compte.most_common(1)[0]
            part_dominant = 100 * compte / len(membres)
        lignes += [
            f"### Groupe {numero + 1}",
            "",
            f"- Taille : {len(membres)} commentaires "
            f"({100 * len(membres) / len(rows):.1f} % du corpus)",
            f"- Ton moyen : {ton['moyenne']:+.2f} "
            f"(positif {ton['positif']}, neutre {ton['neutre']}, négatif {ton['negatif']})",
            f"- Thème dominant du tableau de bord : « {dominant} » "
            f"({part_dominant:.1f} % du groupe)",
        ]
        if not detail:
            lignes.append("")
            continue
        termes = caracteristiques(
            [rows[position].texte for position in indices], textes, stopwords
        )
        lignes.append(
            "- Termes caractéristiques : "
            + ", ".join(
                f"« {terme} » ({compte}, x{lift:.1f})"
                for terme, compte, lift in termes
            )
        )
        lignes.append("")
        centre = centres[numero]
        distances = [
            (math.dist(vecteurs[position], centre), position) for position in indices
        ]
        distances.sort()
        for _, position in distances[:EXEMPLES]:
            texte = " ".join(rows[position].texte.split())
            lignes.append(f"- {texte}")
        lignes.append("")

    autres = sum(1 for row in rows if row.theme == "autre")
    lignes += [
        "## Différence avec les cinq thèmes",
        "",
        "Les cinq thèmes (arbitrage, entraîneur, joueurs, tactique, diffusion) sont "
        "une liste fermée, écrite à la main. Chaque commentaire reçoit le thème dont "
        "la description est la plus proche, ou « autre » sous le seuil.",
        "",
        "Les groupes ci-dessus viennent du texte seul, sans liste de sujets. Ils "
        "peuvent donc couper un thème en plusieurs sujets, ou rassembler des "
        "commentaires que la liste fermée envoie dans « autre ». La colonne « thème "
        "dominant » mesure ce recoupement, groupe par groupe.",
        "",
        f"Dans ce corpus, {autres} commentaires sur {len(rows)} sont classés « autre » "
        f"({100 * autres / len(rows):.1f} %). Les groupes montrent ce que la liste "
        "fermée laisse de côté : un sujet présent dans le corpus sans description "
        "dédiée.",
        "",
    ]
    return "\n".join(lignes)


def explorer(event_id: str) -> tuple[str, str]:
    """Calcule les groupes d'un événement.

    Renvoie le document sans texte de commentaire, puis le document détaillé.
    """
    init_db()
    with Session() as session:
        if not session.get(Event, event_id):
            raise SystemExit(f"événement inconnu : {event_id}")
        rows = rows_of(session, event_id)
    if len(rows) < K_MAX:
        raise SystemExit(
            f"pas assez de commentaires analysés : {len(rows)} pour un minimum de {K_MAX}"
        )
    vecteurs = themes.embed([row.texte for row in rows])
    k, scores, modele = choisir_k(vecteurs)
    return (
        rediger(event_id, rows, vecteurs, k, scores, modele, detail=False),
        rediger(event_id, rows, vecteurs, k, scores, modele, detail=True),
    )


def main() -> None:
    """Commande : python -m app.services.sujets --evenement <id> [--sortie] [--detail]."""
    parser = argparse.ArgumentParser(description="Explore les sujets par KMeans.")
    parser.add_argument("--evenement", required=True, help="identifiant de l'événement")
    parser.add_argument(
        "--sortie",
        default="docs/exploration_sujets.md",
        help="document sans texte de commentaire",
    )
    parser.add_argument(
        "--detail",
        default=f"{config.DATA_DIR}/exploration_sujets.md",
        help="document détaillé avec commentaires, hors Git",
    )
    args = parser.parse_args()
    document, detail = explorer(args.evenement)
    for chemin, contenu in ((args.sortie, document), (args.detail, detail)):
        path = Path(chemin)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contenu, encoding="utf-8")
        print(f"écrit : {path} ({len(contenu)} caractères)")


if __name__ == "__main__":
    main()
