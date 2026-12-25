"""Corrections faites depuis l'interface : modifier ou supprimer un match, retirer une vidéo.

Ces actions corrigent une erreur sans laisser le datalake incohérent :

- modifier change le nom, la compétition ou la date d'un match, en base et dans sa
  fiche gold. L'identifiant, fixé à la création, ne change pas : il nomme le
  dossier gold et le dictionnaire des joueurs du match ;
- retirer une vidéo efface ses commentaires et leurs annotations en base, son
  bronze et son silver, puis réécrit le gold du match pour que les chiffres
  restent justes. Une vidéo déjà figée par la purge ne peut plus être retirée :
  ses termes et ses entités sont additionnés avec ceux des autres vidéos ;
- supprimer un match vide est direct. Supprimer un match qui a des données
  efface tout (base, bronze, silver, gold) et demande une confirmation explicite,
  car les chiffres gardés après la purge ne se retrouvent plus.

Chaque fonction enregistre elle-même la session. Les fichiers sont d'abord mis de
côté dans ``data/retraits/``, puis effacés une fois la base enregistrée : si une
étape échoue, la base revient en arrière et les fichiers reprennent leur place.
"""

import json
import shutil
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select

from app.core import config
from app.db.database import Annotation, Comment, Event, Video
from app.pipeline import analyse, bronze, gold, silver

NOM_MAX = 120


class Refus(Exception):
    """Action refusée pour protéger des données collectées."""


def maintenant() -> datetime:
    """Date et heure UTC courantes."""
    return datetime.now(timezone.utc)


def texte_propre(valeur: str, champ: str) -> str:
    """Retire les espaces en trop ; refuse un texte vide ou trop long."""
    propre = " ".join(valeur.split())
    if not propre:
        raise ValueError(f"{champ} ne peut pas être vide")
    if len(propre) > NOM_MAX:
        raise ValueError(f"{champ} dépasse {NOM_MAX} caractères")
    return propre


def contenu(session, event_id: str) -> tuple[int, int]:
    """Compte les vidéos et les commentaires d'un match."""
    videos = session.query(Video).filter_by(event_id=event_id).count()
    commentaires = (
        session.query(Comment)
        .join(Video, Comment.video_id == Video.id)
        .filter(Video.event_id == event_id)
        .count()
    )
    return videos, commentaires


def verifier_analyse(event_id: str) -> None:
    """Refuse pendant l'analyse du match : elle réécrit sa base et son gold."""
    if analyse.etat(event_id)["etat"] == "en_cours":
        raise Refus("une analyse est en cours sur ce match ; réessayer après")


def modifier(
    session,
    event_id: str,
    nom: str | None = None,
    competition: str | None = None,
    jour: date | None = None,
) -> dict:
    """Change le nom, la compétition ou la date d'un match ; l'identifiant reste."""
    event = session.get(Event, event_id)
    if event is None:
        raise LookupError(f"match inconnu : {event_id}")
    if nom is not None:
        event.nom = texte_propre(nom, "le nom")
    if competition is not None:
        event.competition = texte_propre(competition, "la compétition")
    if jour is not None:
        event.date = jour
    fiche = gold.event_dir(event_id) / "evenement.json"
    if fiche.exists():
        meta = json.loads(fiche.read_text(encoding="utf-8"))
        meta.update(nom=event.nom, competition=event.competition, date=event.date.isoformat())
        fiche.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    session.commit()
    return {
        "id": event.id,
        "nom": event.nom,
        "competition": event.competition,
        "date": event.date.isoformat(),
    }


def mettre_de_cote(chemins: list[Path], nom: str) -> tuple[Path, list[tuple[Path, Path]]]:
    """Déplace des fichiers ou dossiers dans ``data/retraits/`` ; renvoie les déplacements."""
    attente = Path(config.DATA_DIR) / "retraits" / f"{nom}-{maintenant():%Y%m%d%H%M%S%f}"
    deplaces = []
    for chemin in chemins:
        if not chemin.exists():
            continue
        cible = attente / chemin.relative_to(config.DATA_DIR)
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(chemin), str(cible))
        deplaces.append((chemin, cible))
    return attente, deplaces


def remettre(attente: Path, deplaces: list[tuple[Path, Path]]) -> None:
    """Remet en place les fichiers mis de côté, après un échec."""
    for origine, cible in reversed(deplaces):
        origine.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(cible), str(origine))
    shutil.rmtree(attente, ignore_errors=True)


def effacer_annotations(session, commentaires) -> int:
    """Efface les annotations des commentaires donnés ; renvoie leur nombre."""
    ids = list(commentaires)
    if not ids:
        return 0
    return session.execute(delete(Annotation).where(Annotation.comment_id.in_(ids))).rowcount


def figee_dans_gold(event_id: str, video_id: str) -> bool:
    """Vrai si une partition figée du gold compte déjà cette vidéo."""
    for path in gold.partitions(event_id).values():
        if gold.is_frozen(path) and any(
            ligne["video_id"] == video_id
            for ligne in gold.read_table(path / "couverture.parquet")
        ):
            return True
    return False


def retirer_video(session, video_id: str) -> dict:
    """Retire une vidéo, ses commentaires et leurs annotations, puis réécrit le gold."""
    video = session.get(Video, video_id)
    if video is None:
        raise LookupError(f"vidéo inconnue : {video_id}")
    event_id = video.event_id
    verifier_analyse(event_id)
    if figee_dans_gold(event_id, video_id):
        raise Refus(
            "cette vidéo est déjà figée dans le gold par la purge des 30 jours : "
            "ses chiffres ne peuvent plus être séparés de ceux des autres vidéos"
        )
    avait_gold = bool(gold.partitions(event_id))
    ids = list(session.scalars(select(Comment.id).where(Comment.video_id == video_id)))
    annotations = effacer_annotations(session, ids)
    session.delete(video)
    session.flush()

    fichiers = [
        bronze.bronze_path(event_id, video_id, maintenant().date()).parent,
        silver.silver_path(event_id, video_id),
    ]
    attente, deplaces = [], []
    try:
        attente, deplaces = mettre_de_cote(fichiers, video_id)
        gold_reecrit = bool(avait_gold and gold.write_gold(session, event_id))
        session.commit()
    except Exception:
        session.rollback()
        if attente:
            remettre(attente, deplaces)
        raise
    shutil.rmtree(attente, ignore_errors=True)
    return {
        "video": video_id,
        "evenement": event_id,
        "commentaires": len(ids),
        "annotations": annotations,
        "gold_reecrit": gold_reecrit,
    }


def supprimer(session, event_id: str, tout: bool = False) -> dict:
    """Supprime un match.

    Sans ``tout``, seul un match vide est accepté : ni vidéo, ni commentaire, ni
    résultat gold. Avec ``tout``, le match part avec ses vidéos, ses commentaires,
    leurs annotations, son bronze, son silver et son gold ; le journal du gold
    garde la trace de la suppression.
    """
    event = session.get(Event, event_id)
    if event is None:
        raise LookupError(f"match inconnu : {event_id}")
    videos, commentaires = contenu(session, event_id)
    a_du_gold = bool(gold.partitions(event_id))
    if not tout and (videos or commentaires or a_du_gold):
        raise Refus(
            f"le match {event_id} a {videos} vidéo(s), {commentaires} commentaire(s)"
            + (" et des résultats dans le gold" if a_du_gold else "")
            + " : une confirmation est nécessaire pour tout effacer"
        )
    verifier_analyse(event_id)
    nom = event.nom
    ids = session.scalars(
        select(Comment.id).join(Video, Comment.video_id == Video.id).where(Video.event_id == event_id)
    )
    annotations = effacer_annotations(session, ids)
    session.delete(event)
    session.flush()

    racine = Path(config.DATA_DIR)
    attente, deplaces = [], []
    try:
        attente, deplaces = mettre_de_cote(
            [racine / "bronze" / event_id, racine / "silver" / event_id, gold.event_dir(event_id)],
            event_id,
        )
        session.commit()
    except Exception:
        session.rollback()
        if attente:
            remettre(attente, deplaces)
        raise
    shutil.rmtree(attente, ignore_errors=True)
    resultat = {
        "evenement": event_id,
        "nom": nom,
        "videos": videos,
        "commentaires": commentaires,
        "annotations": annotations,
    }
    if videos or commentaires or a_du_gold:
        gold.log_run({"supprime_le": maintenant().isoformat(timespec="seconds"), **resultat})
    return resultat
