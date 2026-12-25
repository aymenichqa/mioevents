"""Fine-tuning du modèle de ton sur les annotations humaines, avec un garde-fou.

Le jeu d'entraînement vient de l'annotation humaine : seuls les commentaires où
les deux annotateurs donnent le même ton sont gardés, et le jeu de test v1 en est
exclu. Une part fixe sert à la validation, pour choisir la meilleure époque.

Le modèle obtenu est comparé au modèle actuel sur le jeu de test v1, langue par
langue. Il n'est **accepté** que s'il fait moins de fautes graves (positif lu
négatif, ou l'inverse) et que son Macro-F1 ne baisse pas. Le modèle est rangé dans
``models/<version>/`` avec sa fiche, et inscrit au registre ``models/registre.json``.
L'activer reste un choix : il faut régler ``SENTIMENT_MODEL`` puis relancer le ton.

    python -m app.modele.entrainer --version mio-v1
"""

import argparse
import csv
import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path

from app.core import config
from app.db.database import Comment, Session, database_name, init_db
from app.modele import annotation
from app.modele.mesures import fautes_graves, macro_f1
from app.services.language import detect_language
from app.services.sentiment import normalize_label

TONS = ("positif", "neutre", "negatif")
LANGUES = ("fr", "en", "ar")
MINIMUM = 300
PART_VALIDATION = 0.15
GRAINE = 2026


def models_dir() -> Path:
    """Dossier des modèles entraînés."""
    return Path(config.MODELS_DIR)


def separer(lignes: list[dict], part: float = PART_VALIDATION) -> tuple[list[dict], list[dict]]:
    """Sépare entraînement et validation, à part égale dans chaque langue et chaque ton.

    L'ordre suit l'empreinte de l'identifiant : la séparation est la même à
    chaque lancement.
    """
    groupes: dict[tuple[str, str], list[dict]] = {}
    for ligne in sorted(lignes, key=lambda item: annotation.empreinte(item["id"])):
        groupes.setdefault((ligne["langue"], ligne["ton"]), []).append(ligne)
    entrainement, validation = [], []
    for groupe in groupes.values():
        nombre = math.floor(len(groupe) * part) if len(groupe) >= 4 else 0
        validation.extend(groupe[:nombre])
        entrainement.extend(groupe[nombre:])
    return entrainement, validation


def repartition(lignes: list[dict]) -> dict:
    """Nombre de lignes par langue et par ton."""
    compte = {langue: {ton: 0 for ton in TONS} for langue in LANGUES}
    for ligne in lignes:
        compte[ligne["langue"]][ligne["ton"]] += 1
    return compte


def mesurer(lignes: list[dict], predictions: list[str]) -> dict:
    """Macro-F1 et fautes graves, au total et par langue."""
    paires = [(ligne["ton"], prediction) for ligne, prediction in zip(lignes, predictions)]
    par_langue = {}
    for langue in LANGUES:
        sous = [paire for ligne, paire in zip(lignes, paires) if ligne["langue"] == langue]
        if sous:
            par_langue[langue] = {
                "lignes": len(sous),
                "macro_f1": macro_f1(sous),
                "fautes_graves": fautes_graves(sous),
            }
    return {
        "lignes": len(paires),
        "macro_f1": macro_f1(paires),
        "fautes_graves": fautes_graves(paires),
        "par_langue": par_langue,
    }


def decider(actuel: dict, candidat: dict) -> dict:
    """Accepte le candidat s'il fait moins de fautes graves sans perdre en Macro-F1.

    Aucune langue ne doit gagner en fautes graves. Les raisons d'un refus sont
    listées, pour savoir quoi annoter ensuite.
    """
    raisons = []
    if candidat["fautes_graves"] >= actuel["fautes_graves"]:
        raisons.append(
            f"fautes graves {candidat['fautes_graves']} % contre {actuel['fautes_graves']} %"
        )
    if candidat["macro_f1"] < actuel["macro_f1"]:
        raisons.append(f"Macro-F1 {candidat['macro_f1']} contre {actuel['macro_f1']}")
    for langue, mesure in candidat["par_langue"].items():
        avant = actuel["par_langue"].get(langue)
        if avant and mesure["fautes_graves"] > avant["fautes_graves"]:
            raisons.append(
                f"{langue} : fautes graves {mesure['fautes_graves']} % "
                f"contre {avant['fautes_graves']} %"
            )
    return {"accepte": not raisons, "raisons": raisons}


def jeu_de_test(session, path: Path | None = None) -> list[dict]:
    """Jeu de test v1 : texte, ton final et langue (lue en base, sinon détectée)."""
    path = path or Path(config.DATA_DIR) / "annotation" / "echantillon.csv"
    if not path.exists():
        raise SystemExit(f"jeu de test absent : {path}")
    with path.open(encoding="utf-8", newline="") as handle:
        lignes = [ligne for ligne in csv.DictReader(handle) if ligne.get("ton_final") in TONS]
    test = []
    for ligne in lignes:
        comment = session.get(Comment, ligne["id"])
        langue = comment.langue if comment else detect_language(ligne["texte"])
        if langue in LANGUES:
            test.append(
                {"id": ligne["id"], "texte": ligne["texte"], "ton": ligne["ton_final"], "langue": langue}
            )
    return test


class Classifieur:
    """Un modèle de ton chargé une fois, qui prédit par lots."""

    def __init__(self, nom: str):
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.tokenizer = AutoTokenizer.from_pretrained(nom)
        self.model = AutoModelForSequenceClassification.from_pretrained(nom)
        self.vers_ton = {
            int(index): normalize_label(label) for index, label in self.model.config.id2label.items()
        }
        self.vers_index = {ton: index for index, ton in self.vers_ton.items()}

    def encoder(self, textes: list[str]):
        """Découpe les textes en jetons, 128 au plus, comme à l'analyse."""
        return self.tokenizer(
            textes, truncation=True, max_length=128, padding=True, return_tensors="pt"
        )

    def predire(self, textes: list[str], lot: int = 32) -> list[str]:
        """Ton prédit pour chaque texte."""
        import torch

        self.model.eval()
        tons = []
        with torch.no_grad():
            for debut in range(0, len(textes), lot):
                sortie = self.model(**self.encoder(textes[debut : debut + lot]))
                tons.extend(self.vers_ton[int(i)] for i in sortie.logits.argmax(dim=-1))
        return tons


def entrainer(
    modele: Classifieur,
    entrainement: list[dict],
    validation: list[dict],
    epoques: int,
    taux: float,
    lot: int,
    journal=print,
) -> dict:
    """Entraîne le modèle et garde l'époque qui fait le moins de fautes graves en validation.

    La perte pondère chaque ton à l'inverse de sa fréquence : le neutre, plus rare,
    n'est pas noyé par les deux autres.
    """
    import torch
    from transformers import get_linear_schedule_with_warmup

    torch.manual_seed(GRAINE)
    aleatoire = random.Random(GRAINE)
    effectifs = {ton: sum(1 for ligne in entrainement if ligne["ton"] == ton) for ton in TONS}
    poids = torch.zeros(len(modele.vers_ton))
    for ton, index in modele.vers_index.items():
        poids[index] = len(entrainement) / (len(TONS) * max(effectifs[ton], 1))
    perte = torch.nn.CrossEntropyLoss(weight=poids)
    optimiseur = torch.optim.AdamW(modele.model.parameters(), lr=taux, weight_decay=0.01)
    pas = epoques * math.ceil(len(entrainement) / lot)
    planning = get_linear_schedule_with_warmup(optimiseur, int(0.1 * pas), pas)

    meilleur, etat_meilleur, garde, historique = None, None, None, []
    for epoque in range(1, epoques + 1):
        modele.model.train()
        ordre = entrainement[:]
        aleatoire.shuffle(ordre)
        total = 0.0
        for debut in range(0, len(ordre), lot):
            paquet = ordre[debut : debut + lot]
            entree = modele.encoder([ligne["texte"] for ligne in paquet])
            cible = torch.tensor([modele.vers_index[ligne["ton"]] for ligne in paquet])
            optimiseur.zero_grad()
            valeur = perte(modele.model(**entree).logits, cible)
            valeur.backward()
            torch.nn.utils.clip_grad_norm_(modele.model.parameters(), 1.0)
            optimiseur.step()
            planning.step()
            total += float(valeur.detach()) * len(paquet)
        mesure = mesurer(validation, modele.predire([ligne["texte"] for ligne in validation]))
        ligne = {"epoque": epoque, "perte": round(total / len(ordre), 4), **mesure}
        historique.append(ligne)
        journal(
            f"époque {epoque} : perte {ligne['perte']}, validation Macro-F1 "
            f"{mesure['macro_f1']}, fautes graves {mesure['fautes_graves']} %"
        )
        cle = (mesure["fautes_graves"], -mesure["macro_f1"])
        if meilleur is None or cle < meilleur:
            meilleur, garde = cle, epoque
            etat_meilleur = {nom: tenseur.clone() for nom, tenseur in modele.model.state_dict().items()}
    modele.model.load_state_dict(etat_meilleur)
    return {"historique": historique, "epoque_gardee": garde}


def inscrire(fiche: dict) -> Path:
    """Ajoute la fiche du modèle au registre."""
    path = models_dir() / "registre.json"
    registre = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    registre = [item for item in registre if item["version"] != fiche["version"]]
    registre.append(fiche)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(registre, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def lancer(version: str, base: str, epoques: int, taux: float, lot: int, minimum: int) -> dict:
    """Entraîne, compare au modèle actuel, range le modèle et l'inscrit au registre."""
    dossier = models_dir() / version
    if dossier.exists():
        raise SystemExit(f"refus : la version {version} existe déjà dans {dossier}")
    with Session() as session:
        lignes = annotation.jeu_retenu(session)
        test = jeu_de_test(session)
    if len(lignes) < minimum:
        raise SystemExit(
            f"refus : {len(lignes)} commentaires retenus, il en faut au moins {minimum}. "
            "Continuer l'annotation à deux."
        )
    test_ids = {ligne["id"] for ligne in test}
    if test_ids & {ligne["id"] for ligne in lignes}:
        raise SystemExit("refus : des commentaires du jeu de test sont dans l'entraînement")
    entrainement, validation = separer(lignes)
    print(f"entraînement {len(entrainement)}, validation {len(validation)}, test {len(test)}")

    actuel = Classifieur(config.SENTIMENT_MODEL)
    mesure_actuel = mesurer(test, actuel.predire([ligne["texte"] for ligne in test]))
    del actuel

    candidat = Classifieur(base)
    suivi = entrainer(candidat, entrainement, validation, epoques, taux, lot)
    mesure_candidat = mesurer(test, candidat.predire([ligne["texte"] for ligne in test]))
    decision = decider(mesure_actuel, mesure_candidat)

    dossier.mkdir(parents=True)
    candidat.model.save_pretrained(dossier)
    candidat.tokenizer.save_pretrained(dossier)
    fiche = {
        "version": version,
        "cree_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base": base,
        "compare_a": config.SENTIMENT_MODEL,
        "reglages": {"epoques": epoques, "taux": taux, "lot": lot, "graine": GRAINE},
        "donnees": {
            "entrainement": repartition(entrainement),
            "validation": repartition(validation),
            "evenements": sorted({ligne["evenement"] for ligne in lignes if ligne["evenement"]}),
        },
        "entrainement": suivi,
        "test_v1": {"actuel": mesure_actuel, "candidat": mesure_candidat},
        "decision": decision,
    }
    (dossier / "fiche.json").write_text(
        json.dumps(fiche, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    inscrire(fiche)
    return fiche


def main() -> None:
    """Commande : python -m app.modele.entrainer --version <nom>."""
    parser = argparse.ArgumentParser(description="Fine-tune le modèle de ton.")
    parser.add_argument("--version", required=True, help="nom du modèle, par exemple mio-v1")
    parser.add_argument("--base", default=config.SENTIMENT_MODEL, help="modèle de départ")
    parser.add_argument("--epoques", type=int, default=4)
    parser.add_argument("--taux", type=float, default=2e-5, help="taux d'apprentissage")
    parser.add_argument("--lot", type=int, default=16)
    parser.add_argument("--minimum", type=int, default=MINIMUM, help="commentaires retenus exigés")
    args = parser.parse_args()
    print(f"base : {database_name()}")
    init_db()
    fiche = lancer(args.version, args.base, args.epoques, args.taux, args.lot, args.minimum)
    actuel, candidat = fiche["test_v1"]["actuel"], fiche["test_v1"]["candidat"]
    print(f"test v1, modèle actuel : Macro-F1 {actuel['macro_f1']}, fautes graves {actuel['fautes_graves']} %")
    print(f"test v1, candidat     : Macro-F1 {candidat['macro_f1']}, fautes graves {candidat['fautes_graves']} %")
    if fiche["decision"]["accepte"]:
        print(f"accepté. Pour l'activer : SENTIMENT_MODEL=/app/models/{args.version} dans .env,")
        print("puis relancer le ton de chaque événement avec --tout, et le gold.")
    else:
        print("refusé : " + " ; ".join(fiche["decision"]["raisons"]))


if __name__ == "__main__":
    main()
