"""Évalue la baseline et le modèle sur l'échantillon annoté.

Usage, depuis la racine du projet, avec une base de test qui contient les
commentaires de l'échantillon :

    cd backend && ../.venv/Scripts/python ../evaluation/evaluer.py

Le ton de référence est la colonne ``ton_final`` si elle existe, sinon
``annotateur_1``. Tant que les deux annotateurs n'ont pas rempli toutes les
lignes, le script affiche « annotation incomplète » et s'arrête : un Macro-F1
sur une partie de l'échantillon ne prouve rien.

Pour la robustesse, `--corpus` lit un corpus public au format CSV avec les
colonnes `texte`, `ton` (positif, neutre, negatif) et `langue` (fr, en, ar). Les
noms `text`, `label` et `language` sont aussi acceptés. Le modèle et la
baseline sont alors comparés langue par langue, sans accès à la base. Le script
ne télécharge aucun corpus : il faut le fichier sur le disque.
"""

import argparse
import csv
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
# Sur la machine, le code est dans backend/ ; dans le conteneur, il est à la racine.
for BASE in (RACINE / "backend", RACINE):
    if str(BASE) not in sys.path:
        sys.path.insert(0, str(BASE))

import baseline  # noqa: E402
from metriques import cohen_kappa, courbe_confiance, macro_f1  # noqa: E402

TONS = ("positif", "neutre", "negatif")
LANGUES = ("fr", "en", "ar")


def lire(path: Path) -> list[dict]:
    """Lit le fichier d'annotation et garde les lignes utiles."""
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            {cle: (valeur or "").strip() for cle, valeur in ligne.items()}
            for ligne in csv.DictReader(handle)
        ]


def annotees(lignes: list[dict]) -> list[dict]:
    """Garde les lignes où les deux annotateurs ont donné un ton connu."""
    return [
        ligne
        for ligne in lignes
        if ligne.get("annotateur_1") in TONS and ligne.get("annotateur_2") in TONS
    ]


def lire_corpus(path: Path) -> list[dict]:
    """Lit un corpus public : texte, ton et langue, sans autre colonne obligatoire."""
    with path.open(encoding="utf-8", newline="") as handle:
        lecteur = csv.DictReader(handle)
        champs = {nom.strip().casefold(): nom for nom in (lecteur.fieldnames or [])}

        def choisir(*noms: str) -> str | None:
            for nom in noms:
                if nom in champs:
                    return champs[nom]
            return None

        colonne_texte = choisir("texte", "text")
        colonne_ton = choisir("ton", "label", "sentiment")
        colonne_langue = choisir("langue", "language", "lang")
        if not colonne_texte or not colonne_ton or not colonne_langue:
            raise SystemExit("colonnes attendues : texte, ton, langue")
        lignes = []
        for ligne in lecteur:
            ton = (ligne.get(colonne_ton) or "").strip().casefold()
            langue = (ligne.get(colonne_langue) or "").strip().casefold()
            texte = (ligne.get(colonne_texte) or "").strip()
            if ton not in TONS or langue not in LANGUES or not texte:
                continue
            lignes.append({"texte": texte, "ton": ton, "langue": langue})
    return lignes


def evaluer_corpus(path: Path) -> list[dict]:
    """Compare le modèle et la baseline sur un corpus public, langue par langue.

    Les lignes dont le ton sort des trois classes, ou dont la langue n'est ni le
    français, ni l'anglais, ni l'arabe, sont écartées. Le corpus sert à mesurer la
    robustesse hors YouTube : ses textes ne viennent pas des commentaires du
    projet.
    """
    from app.services import sentiment

    lignes = lire_corpus(path)
    if not lignes:
        raise SystemExit("corpus vide : aucune ligne fr, en ou ar avec un ton connu")
    predictions = sentiment.analyze_batch([ligne["texte"] for ligne in lignes])
    mesures = []
    for langue in LANGUES:
        indices = [
            position
            for position, ligne in enumerate(lignes)
            if ligne["langue"] == langue and predictions[position] is not None
        ]
        if not indices:
            continue
        modele = [
            (lignes[position]["ton"], predictions[position]["sentiment"])
            for position in indices
        ]
        lexique = [
            (lignes[position]["ton"], baseline.predict(lignes[position]["texte"]))
            for position in indices
        ]
        mesures.append(
            {
                "langue": langue,
                "lignes": len(indices),
                "modele": macro_f1(modele),
                "baseline": macro_f1(lexique),
            }
        )
    return mesures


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


def afficher_corpus(path: Path) -> None:
    """Affiche les Macro-F1 du corpus public, langue par langue."""
    mesures = evaluer_corpus(path)
    print(f"Corpus public : {path.name}")
    print("langue  lignes  Macro-F1 modèle  Macro-F1 baseline")
    for mesure in mesures:
        print(
            f"{mesure['langue']:>6}  {mesure['lignes']:>6}  "
            f"{mesure['modele']:>15}  {mesure['baseline']:>17}"
        )
    print("La baseline est le lexique de mots et d'emojis de evaluation/baseline.py.")


def main() -> None:
    """Affiche l'accord entre annotateurs, les Macro-F1 et la courbe de confiance."""
    parser = argparse.ArgumentParser(description="Évalue le modèle et la baseline.")
    parser.add_argument(
        "--fichier",
        default=str(RACINE / "data" / "annotation" / "echantillon.csv"),
        help="fichier d'annotation",
    )
    parser.add_argument(
        "--corpus",
        help="corpus public CSV (texte, ton, langue) pour la robustesse",
    )
    args = parser.parse_args()
    if args.corpus:
        afficher_corpus(Path(args.corpus))
        return

    lignes = lire(Path(args.fichier))
    pretes = annotees(lignes)
    if len(pretes) < len(lignes):
        print(
            f"annotation incomplète : {len(pretes)} lignes sur {len(lignes)} "
            "annotées par les deux annotateurs."
        )
        print("Aucune mesure n'est affichée tant que l'annotation n'est pas complète.")
        return

    infos = contexte([ligne["id"] for ligne in pretes])
    absentes = [ligne for ligne in pretes if not infos.get(ligne["id"], {}).get("sentiment")]
    if absentes:
        print(
            f"{len(absentes)} commentaires de l'échantillon sont absents de la base "
            "ou sans ton : ils sont exclus des mesures du modèle."
        )
    accord = cohen_kappa([(ligne["annotateur_1"], ligne["annotateur_2"]) for ligne in pretes])
    print(f"Accord de Cohen entre annotateurs : {accord} sur {len(pretes)} lignes.")

    for langue in LANGUES:
        sous = [
            ligne
            for ligne in pretes
            if infos.get(ligne["id"], {}).get("langue") == langue
            and infos[ligne["id"]].get("sentiment")
        ]
        if not sous:
            continue
        reference = [(ligne["annotateur_1"], ligne["annotateur_2"]) for ligne in sous]
        modele = [
            (
                ligne.get("ton_final") or ligne["annotateur_1"],
                infos[ligne["id"]]["sentiment"],
            )
            for ligne in sous
        ]
        lexique = [
            (ligne.get("ton_final") or ligne["annotateur_1"], baseline.predict(ligne["texte"]))
            for ligne in sous
        ]
        print(
            f"{langue} : {len(sous)} lignes, Macro-F1 modèle {macro_f1(modele)}, "
            f"baseline {macro_f1(lexique)}, accord entre annotateurs {cohen_kappa(reference)}."
        )

    triplets = [
        (
            ligne.get("ton_final") or ligne["annotateur_1"],
            infos[ligne["id"]]["sentiment"],
            infos[ligne["id"]]["score"] or 0.0,
        )
        for ligne in pretes
        if infos.get(ligne["id"], {}).get("sentiment")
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
