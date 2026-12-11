"""Évalue la baseline et le modèle sur l'échantillon annoté à la main.

Usage, depuis la racine du projet, avec une base de test qui contient les
commentaires de l'échantillon :

    cd backend && ../.venv/Scripts/python ../evaluation/evaluer.py

Tant que deux personnes n'ont pas annoté toutes les lignes, le script affiche
« annotation incomplète » et s'arrête : un Macro-F1 sur une partie de
l'échantillon ne prouve rien.
"""

import argparse
import csv
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

import baseline  # noqa: E402
from metriques import cohen_kappa, courbe_confiance, macro_f1  # noqa: E402

TONS = ("positif", "neutre", "negatif")


def lire(path: Path) -> list[dict]:
    """Lit le fichier d'annotation et garde les lignes utiles."""
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            {cle: (valeur or "").strip() for cle, valeur in ligne.items()}
            for ligne in csv.DictReader(handle)
        ]


def annotees(lignes: list[dict]) -> list[dict]:
    """Garde les lignes où deux personnes ont donné un ton connu."""
    return [
        ligne
        for ligne in lignes
        if ligne.get("annotateur_1") in TONS and ligne.get("annotateur_2") in TONS
    ]


def contexte(ids: list[str]) -> dict:
    """Lit en base le ton du modèle, son score et la langue de chaque commentaire."""
    from app.db.database import Comment, Session

    with Session() as session:
        rows = session.query(Comment).filter(Comment.id.in_(ids)).all()
        return {
            row.id: {
                "langue": row.langue,
                "sentiment": row.sentiment,
                "score": row.sentiment_score,
            }
            for row in rows
        }


def main() -> None:
    """Affiche l'accord entre annotateurs, les Macro-F1 et la courbe de confiance."""
    parser = argparse.ArgumentParser(description="Évalue le modèle et la baseline.")
    parser.add_argument(
        "--fichier",
        default=str(RACINE / "data" / "annotation" / "echantillon.csv"),
        help="fichier d'annotation",
    )
    args = parser.parse_args()
    lignes = lire(Path(args.fichier))
    pretes = annotees(lignes)
    if len(pretes) < len(lignes):
        print(
            f"annotation incomplète : {len(pretes)} lignes sur {len(lignes)} "
            "annotées par les deux personnes."
        )
        print("Aucune mesure n'est affichée tant que l'annotation n'est pas complète.")
        return

    infos = contexte([ligne["id"] for ligne in pretes])
    accord = cohen_kappa([(ligne["annotateur_1"], ligne["annotateur_2"]) for ligne in pretes])
    print(f"Accord de Cohen entre annotateurs : {accord} sur {len(pretes)} lignes.")

    for langue in ("fr", "en"):
        sous = [ligne for ligne in pretes if infos.get(ligne["id"], {}).get("langue") == langue]
        if not sous:
            continue
        reference = [(ligne["annotateur_1"], ligne["annotateur_2"]) for ligne in sous]
        modele = [
            (
                ligne["annotateur_1"],
                infos.get(ligne["id"], {}).get("sentiment") or "neutre",
            )
            for ligne in sous
        ]
        lexique = [
            (ligne["annotateur_1"], baseline.predict(ligne["texte"])) for ligne in sous
        ]
        print(
            f"{langue} : {len(sous)} lignes, Macro-F1 modèle {macro_f1(modele)}, "
            f"baseline {macro_f1(lexique)}, accord humain {cohen_kappa(reference)}."
        )

    triplets = [
        (
            ligne["annotateur_1"],
            infos.get(ligne["id"], {}).get("sentiment") or "neutre",
            infos.get(ligne["id"], {}).get("score") or 0.0,
        )
        for ligne in pretes
    ]
    print("Courbe confiance / précision du modèle :")
    print("seuil  commentaires  précision  couverture")
    for ligne in courbe_confiance(triplets):
        print(
            f"{ligne['seuil']:.2f}  {ligne['commentaires']:>12}  "
            f"{ligne['precision']:>10.3f}  {ligne['couverture']:>9.1f} %"
        )


if __name__ == "__main__":
    main()
