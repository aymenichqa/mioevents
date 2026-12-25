"""Annotation humaine du ton, pour constituer le jeu d'entraînement du modèle.

Deux annotateurs lisent les commentaires à l'aveugle : le ton du modèle ne leur
est jamais montré. Un commentaire sert à l'entraînement quand les deux
annotateurs lui donnent le même ton. Les commentaires du jeu de test v1
(``data/annotation/echantillon.csv``) ne sont jamais proposés : un modèle ne
s'évalue pas sur ce qu'il a appris.

L'ordre de passage ne dépend pas du modèle : il suit une empreinte de
l'identifiant, donc un tirage fixe et reproductible. Les commentaires déjà lus
par l'autre annotateur passent d'abord, pour obtenir vite des doubles
annotations. Sans langue demandée, la langue la moins annotée passe d'abord.
"""

import csv
import hashlib
from pathlib import Path

from sqlalchemy import select

from app.core import config
from app.db.database import Annotation, Comment, Video
from app.modele.mesures import cohen_kappa

TONS = ("positif", "neutre", "negatif")
LANGUES = ("fr", "en", "ar")
ANNOTATEURS = ("1", "2")


def test_ids(path: Path | None = None) -> set[str]:
    """Identifiants du jeu de test v1, exclus de l'annotation d'entraînement."""
    path = path or Path(config.DATA_DIR) / "annotation" / "echantillon.csv"
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as handle:
        return {ligne["id"] for ligne in csv.DictReader(handle) if ligne.get("id")}


def empreinte(comment_id: str) -> str:
    """Ordre de passage fixe, indépendant du modèle et de la date."""
    return hashlib.sha1(comment_id.encode("utf-8")).hexdigest()


def candidats(session) -> list:
    """Commentaires annotables : fr, en ou ar, non répétitifs, hors jeu de test."""
    exclus = test_ids()
    rows = session.scalars(
        select(Comment).where(Comment.repetitif.is_(False), Comment.langue.in_(LANGUES))
    ).all()
    return [row for row in rows if row.id not in exclus]


def annotations(session) -> dict[str, dict[str, Annotation]]:
    """Annotations par commentaire, puis par annotateur."""
    resultat: dict[str, dict[str, Annotation]] = {}
    for ligne in session.scalars(select(Annotation)):
        resultat.setdefault(ligne.comment_id, {})[ligne.annotateur] = ligne
    return resultat


def suivant(
    session, annotateur: str, langue: str | None = None, exclure: set[str] | None = None
) -> dict | None:
    """Donne le prochain commentaire à annoter, sans le ton du modèle.

    ``exclure`` écarte les commentaires passés pendant la séance.
    """
    deja = annotations(session)
    autre = "2" if annotateur == "1" else "1"
    exclure = exclure or set()
    libres = [
        row
        for row in candidats(session)
        if annotateur not in deja.get(row.id, {}) and row.id not in exclure
    ]
    if langue:
        libres = [row for row in libres if row.langue == langue]
    elif libres:
        faits = {code: 0 for code in LANGUES}
        for row in candidats(session):
            if annotateur in deja.get(row.id, {}):
                faits[row.langue] += 1
        presentes = {row.langue for row in libres}
        cible = min(sorted(presentes), key=lambda code: faits[code])
        libres = [row for row in libres if row.langue == cible]
    if not libres:
        return None
    libres.sort(key=lambda row: (autre not in deja.get(row.id, {}), empreinte(row.id)))
    row = libres[0]
    video = session.get(Video, row.video_id)
    return {
        "id": row.id,
        "texte": row.texte,
        "langue": row.langue,
        "evenement": video.event_id if video else None,
        "restants": len(libres),
    }


def enregistrer(
    session, comment_id: str, annotateur: str, ton: str, ironie: bool, doute: bool
) -> Annotation:
    """Enregistre ou remplace l'annotation d'un commentaire par un annotateur."""
    if annotateur not in ANNOTATEURS:
        raise ValueError("annotateur attendu : 1 ou 2")
    if ton not in TONS:
        raise ValueError("ton attendu : positif, neutre ou negatif")
    if comment_id in test_ids():
        raise ValueError("ce commentaire appartient au jeu de test")
    if not session.get(Comment, comment_id):
        raise ValueError("commentaire inconnu")
    ligne = session.get(Annotation, (comment_id, annotateur))
    if ligne is None:
        ligne = Annotation(comment_id=comment_id, annotateur=annotateur)
        session.add(ligne)
    ligne.ton, ligne.ironie, ligne.doute = ton, ironie, doute
    return ligne


def jeu_retenu(session) -> list[dict]:
    """Commentaires où les deux annotateurs donnent le même ton : le jeu d'entraînement."""
    retenus = []
    for comment_id, par in annotations(session).items():
        if set(par) != set(ANNOTATEURS) or par["1"].ton != par["2"].ton:
            continue
        comment = session.get(Comment, comment_id)
        if comment is None:
            continue
        video = session.get(Video, comment.video_id)
        retenus.append(
            {
                "id": comment_id,
                "texte": comment.texte,
                "langue": comment.langue,
                "evenement": video.event_id if video else None,
                "ton": par["1"].ton,
            }
        )
    return sorted(retenus, key=lambda ligne: empreinte(ligne["id"]))


def bilan(session) -> dict:
    """Avancement : annotations par personne, accord, et jeu retenu par langue et ton."""
    par_commentaire = annotations(session)
    langues = {
        row.id: row.langue
        for row in session.scalars(select(Comment).where(Comment.id.in_(list(par_commentaire))))
    }
    doubles = [par for par in par_commentaire.values() if set(par) == set(ANNOTATEURS)]
    paires = [(par["1"].ton, par["2"].ton) for par in doubles]
    retenu = {code: {ton: 0 for ton in TONS} for code in LANGUES}
    for comment_id, par in par_commentaire.items():
        if set(par) == set(ANNOTATEURS) and par["1"].ton == par["2"].ton:
            langue = langues.get(comment_id)
            if langue in retenu:
                retenu[langue][par["1"].ton] += 1
    accords = sum(1 for gauche, droite in paires if gauche == droite)
    return {
        "annotateurs": {
            code: sum(1 for par in par_commentaire.values() if code in par)
            for code in ANNOTATEURS
        },
        "doubles": len(doubles),
        "accords": accords,
        "accord": round(100 * accords / len(paires), 1) if paires else 0.0,
        "kappa": cohen_kappa(paires) if paires else None,
        "retenus": retenu,
        "total_retenus": accords,
        "exclus_test": len(test_ids()),
    }
