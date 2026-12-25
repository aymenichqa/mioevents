"""Contrôle les réponses d'annotation et assemble le fichier final.

Usage, depuis la racine du projet :

    python evaluation/assembler.py annotateur_1 <réponse.txt>
    python evaluation/assembler.py annotateur_2 <réponse.txt>
    python evaluation/assembler.py fusionner
    python evaluation/assembler.py arbitrer <réponse.txt>

Une réponse d'annotateur est au format `id;ton;ironie;doute`, une ligne par
commentaire. Le script vérifie les `id` et les valeurs, puis écrit
`annotation_1.csv` ou `annotation_2.csv`.

`fusionner` écrit les deux tons dans `echantillon.csv`, seulement quand les deux
copies ont un ton valide pour toutes les lignes.

`arbitrer` lit la réponse de l'arbitre au format `id;ton`, pour les lignes en
désaccord seulement, puis écrit `ton_final` : le ton majoritaire des trois
annotateurs. Si les trois tons diffèrent, `ton_final` vaut `neutre` et `doute`
vaut `oui`. Une ligne en accord prend directement le ton commun.
"""

import csv
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
ANNOTATION = RACINE / "data" / "annotation"
ECHANTILLON = ANNOTATION / "echantillon.csv"
TONS = ("positif", "neutre", "negatif")
CHAMPS = ["id", "texte", "annotateur_1", "annotateur_2", "ironie", "doute"]
CHAMPS_ARBITRES = ["id", "texte", "annotateur_1", "annotateur_2", "ton_final", "ironie", "doute"]
COLONNES = {"annotateur_1": "1", "annotateur_2": "2"}


def lire_csv(path: Path) -> list[dict]:
    """Lit un fichier CSV d'annotation, ligne par ligne."""
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def ecrire(path: Path, lignes: list[dict], champs: list[str] = CHAMPS) -> None:
    """Écrit un fichier CSV avec les colonnes données ; les autres sont ignorées."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=champs, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(lignes)


def lire_reponse(path: Path, nombre_champs: int) -> tuple[list[tuple[str, ...]], list[str]]:
    """Lit une réponse `id;ton[;ironie;doute]` et liste les erreurs de format."""
    lignes, erreurs = [], []
    for numero, brute in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not brute.strip():
            continue
        champs = [champ.strip() for champ in brute.split(";")]
        if len(champs) != nombre_champs:
            erreurs.append(
                f"ligne {numero} : {nombre_champs} champs attendus, {len(champs)} trouvés"
            )
            continue
        cle, *valeurs = champs
        valeurs = [valeur.casefold() for valeur in valeurs]
        if valeurs[0] not in TONS:
            erreurs.append(f"ligne {numero} ({cle}) : ton invalide « {valeurs[0]} »")
        for nom, valeur in zip(("ironie", "doute"), valeurs[1:]):
            if valeur not in ("", "oui"):
                erreurs.append(f"ligne {numero} ({cle}) : {nom} invalide « {valeur} »")
        lignes.append((cle, *valeurs))
    return lignes, erreurs


def controler(lignes: list[tuple[str, ...]], ids: list[str]):
    """Repère les `id` en double, inconnus et manquants d'une réponse."""
    vus = Counter(cle for cle, *_ in lignes)
    doubles = [cle for cle, nombre in vus.items() if nombre > 1]
    inconnus = [cle for cle in vus if cle not in ids]
    manquants = [cle for cle in ids if cle not in vus]
    return doubles, inconnus, manquants


def signaler(titre: str, erreurs, doubles, inconnus, manquants) -> None:
    """Affiche les problèmes d'une réponse et s'arrête si elle est inutilisable."""
    print(titre)
    for nom, liste in (
        ("Erreurs de format", erreurs),
        ("id en double", doubles),
        ("id inconnus", inconnus),
        ("id manquants", manquants),
    ):
        if liste:
            print(f"{nom} ({len(liste)}) :")
            for element in liste:
                print(f"  {element}")
    if erreurs or doubles or inconnus:
        raise SystemExit("Corrige ces problèmes avant d'assembler.")


def assembler(colonne: str, chemin: Path) -> None:
    """Contrôle la réponse d'un annotateur et écrit sa copie de l'échantillon."""
    echantillon = lire_csv(ECHANTILLON)
    ids = [ligne["id"] for ligne in echantillon]
    reponse, erreurs = lire_reponse(chemin, 4)
    doubles, inconnus, manquants = controler(reponse, ids)
    signaler(
        f"Réponse de {colonne} : {len(reponse)} lignes pour {len(ids)} attendues.",
        erreurs,
        doubles,
        inconnus,
        manquants,
    )
    par_id = {cle: (ton, ironie, doute) for cle, ton, ironie, doute in reponse}
    resultat = []
    for ligne in echantillon:
        ton, ironie, doute = par_id.get(ligne["id"], ("", "", ""))
        resultat.append({**ligne, colonne: ton, "ironie": ironie, "doute": doute})
    sortie = ANNOTATION / f"annotation_{COLONNES[colonne]}.csv"
    ecrire(sortie, resultat)
    print(f"Écrit : {sortie} ({len(reponse)} lignes remplies sur {len(ids)}).")
    if manquants:
        print(
            "Il manque des lignes : réunis la réponse complète dans un fichier, "
            "puis relance la commande."
        )


def fusionner() -> None:
    """Réunit les deux copies dans echantillon.csv et affiche l'accord brut."""
    chemin_1 = ANNOTATION / "annotation_1.csv"
    chemin_2 = ANNOTATION / "annotation_2.csv"
    if not chemin_1.exists() or not chemin_2.exists():
        raise SystemExit("annotation_1.csv et annotation_2.csv sont nécessaires.")
    echantillon = lire_csv(ECHANTILLON)
    par_1 = {ligne["id"]: ligne for ligne in lire_csv(chemin_1)}
    par_2 = {ligne["id"]: ligne for ligne in lire_csv(chemin_2)}
    resultat, incompletes, accords = [], 0, 0
    for ligne in echantillon:
        un = par_1.get(ligne["id"], {})
        deux = par_2.get(ligne["id"], {})
        ton_1 = un.get("annotateur_1", "")
        ton_2 = deux.get("annotateur_2", "")
        if ton_1 not in TONS or ton_2 not in TONS:
            incompletes += 1
        elif ton_1 == ton_2:
            accords += 1
        nouvelle = {**ligne, "annotateur_1": ton_1, "annotateur_2": ton_2}
        for drapeau in ("ironie", "doute"):
            valeurs = (un.get(drapeau, ""), deux.get(drapeau, ""))
            nouvelle[drapeau] = "oui" if "oui" in valeurs else ""
        resultat.append(nouvelle)
    if incompletes:
        raise SystemExit(
            f"Fusion impossible : {incompletes} lignes sans deux tons valides sur "
            f"{len(resultat)}. echantillon.csv n'a pas été modifié."
        )
    # Les tons ont pu changer : un ancien ton_final ne vaut plus, il faut réarbitrer.
    ecrire(ECHANTILLON, resultat)
    print(f"Fusion écrite dans {ECHANTILLON} : {len(resultat)} lignes.")
    print(f"Accord brut entre les deux annotateurs : {accords} sur {len(resultat)}.")
    print(f"Lignes en désaccord, à arbitrer : {len(resultat) - accords}.")
    print(
        "Drapeaux oui : ironie "
        f"{sum(1 for ligne in resultat if ligne['ironie'] == 'oui')}, doute "
        f"{sum(1 for ligne in resultat if ligne['doute'] == 'oui')}."
    )


def ton_majoritaire(tons: list[str]) -> str | None:
    """Donne le ton présent au moins deux fois, ou None si tous diffèrent."""
    ton, nombre = Counter(tons).most_common(1)[0]
    return ton if nombre >= 2 else None


def arbitrer(chemin: Path) -> None:
    """Écrit ton_final : ton commun, ou ton majoritaire avec celui de l'arbitre."""
    echantillon = lire_csv(ECHANTILLON)
    if any(ligne.get("annotateur_1") not in TONS or ligne.get("annotateur_2") not in TONS
           for ligne in echantillon):
        raise SystemExit("Lance d'abord fusionner : chaque ligne doit avoir deux tons.")
    desaccords = [
        ligne["id"] for ligne in echantillon if ligne["annotateur_1"] != ligne["annotateur_2"]
    ]
    reponse, erreurs = lire_reponse(chemin, 2)
    doubles, inconnus, manquants = controler(reponse, desaccords)
    signaler(
        f"Arbitrage : {len(reponse)} lignes pour {len(desaccords)} désaccords.",
        erreurs,
        doubles,
        inconnus,
        manquants,
    )
    if manquants:
        raise SystemExit("Arbitrage incomplet : echantillon.csv n'a pas été modifié.")
    arbitre = {cle: ton for cle, ton in reponse}
    resultat, egalites = [], 0
    for ligne in echantillon:
        nouvelle = dict(ligne)
        if ligne["id"] in arbitre:
            tons = [ligne["annotateur_1"], ligne["annotateur_2"], arbitre[ligne["id"]]]
            majoritaire = ton_majoritaire(tons)
            if majoritaire is None:
                egalites += 1
                nouvelle["ton_final"] = "neutre"
                nouvelle["doute"] = "oui"
            else:
                nouvelle["ton_final"] = majoritaire
        else:
            nouvelle["ton_final"] = ligne["annotateur_1"]
        resultat.append(nouvelle)
    ecrire(ECHANTILLON, resultat, CHAMPS_ARBITRES)
    print(f"ton_final écrit dans {ECHANTILLON} : {len(resultat)} lignes.")
    print(f"Désaccords arbitrés : {len(desaccords)}, dont {egalites} égalités mises à neutre.")
    print("Répartition :", dict(Counter(ligne["ton_final"] for ligne in resultat)))


def main() -> None:
    """Lit la commande et lance l'étape demandée."""
    if len(sys.argv) == 2 and sys.argv[1] == "fusionner":
        fusionner()
        return
    if len(sys.argv) == 3 and sys.argv[1] in COLONNES:
        assembler(sys.argv[1], Path(sys.argv[2]))
        return
    if len(sys.argv) == 3 and sys.argv[1] == "arbitrer":
        arbitrer(Path(sys.argv[2]))
        return
    raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
