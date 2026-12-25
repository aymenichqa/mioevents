"""Routes de l'API : événements, vidéos, import, statistiques et tableau de bord."""

import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core import config
from app.core.config import LANGUES
from app.db.database import Comment, Event, Session, Video
from app.modele import annotation as annotation_humaine
from app.pipeline import analyse, gestion, gold, run
from app.services import laboratoire, tableau, youtube

router = APIRouter()

SourceType = Literal["resume", "reactions", "conference", "rediffusion", "autre"]

# Les commentaires réels d'un match s'étalent sur une journée :
# une tranche d'une heure laisse chaque tranche remplie.
TRANCHE_DEFAUT = 60


def check_key(x_api_key: str = Header(default="")) -> None:
    """Refuse la requête si la clé d'accès d'en-tête ne correspond pas."""
    if not config.APP_API_KEY or x_api_key != config.APP_API_KEY:
        raise HTTPException(401, "Clé API manquante ou incorrecte")


def slug(texte: str) -> str:
    """Réduit un texte à des lettres latines, des chiffres et des tirets : « Real Ávila » → real-avila."""
    ascii_text = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def build_event_id(competition: str, day: date, equipe_a: str, equipe_b: str) -> str:
    """Construit l'identifiant competition-date-equipeA-equipeB."""
    return slug(f"{competition}-{day.isoformat()}-{equipe_a}-{equipe_b}")


class EventIn(BaseModel):
    """Corps de POST /events."""

    nom: str
    competition: str
    date: date
    equipe_a: str
    equipe_b: str


class AnnotationIn(BaseModel):
    """Corps de POST /annotation."""

    comment_id: str
    annotateur: Literal["1", "2"]
    ton: Literal["positif", "neutre", "negatif"]
    ironie: bool = False
    doute: bool = False


class LabIn(BaseModel):
    """Corps de POST /lab : un commentaire tapé à la main."""

    texte: str = Field(min_length=1, max_length=laboratoire.TAILLE_MAX)


class EvenementModifie(BaseModel):
    """Corps de PATCH /events/{id} : les champs absents ne changent pas."""

    nom: str | None = Field(default=None, max_length=gestion.NOM_MAX)
    competition: str | None = Field(default=None, max_length=gestion.NOM_MAX)
    jour: date | None = Field(default=None, alias="date")


class VideoIn(BaseModel):
    """Corps de POST /events/{id}/videos."""

    url: str
    source_type: SourceType = "autre"
    titre: str = ""
    chaine: str = ""


def event_to_dict(event: Event, videos: int, comptes: dict | None = None) -> dict:
    """Sérialise un événement pour l'API, avec ses volumes s'ils sont donnés."""
    donnees = {
        "id": event.id,
        "nom": event.nom,
        "competition": event.competition,
        "date": event.date.isoformat(),
        "videos": videos,
    }
    if comptes is not None:
        donnees["commentaires"] = comptes.get("commentaires", 0)
        donnees["a_analyser"] = comptes.get("a_analyser", 0)
    return donnees


def a_analyser_filtre():
    """Condition SQL d'un commentaire qui attend l'analyse du ton."""
    return (
        Comment.repetitif.is_(False),
        Comment.langue.in_(LANGUES),
        Comment.sentiment.is_(None),
    )


def event_rows(session, event_id: str) -> tuple[list[Video], list[Comment]]:
    """Renvoie les vidéos et les commentaires d'un événement."""
    videos = session.scalars(
        select(Video).where(Video.event_id == event_id).order_by(Video.id)
    ).all()
    if not videos:
        return [], []
    rows = session.scalars(
        select(Comment)
        .where(Comment.video_id.in_([video.id for video in videos]))
        .order_by(Comment.published_at)
    ).all()
    return list(videos), list(rows)


@router.post("/events", dependencies=[Depends(check_key)])
def create_event(body: EventIn):
    """Crée un match et renvoie son identifiant, construit une fois pour toutes."""
    try:
        nom = gestion.texte_propre(body.nom, "le nom")
        competition = gestion.texte_propre(body.competition, "la compétition")
        equipes = [gestion.texte_propre(equipe, "une équipe") for equipe in (body.equipe_a, body.equipe_b)]
    except ValueError as error:
        raise HTTPException(422, str(error))
    if not all(slug(texte) for texte in (competition, *equipes)):
        raise HTTPException(
            422, "Écrire la compétition et les équipes en lettres latines : elles forment l'identifiant"
        )
    event_id = build_event_id(competition, body.date, *equipes)
    with Session.begin() as session:
        if session.get(Event, event_id):
            raise HTTPException(409, "Événement déjà présent")
        session.add(Event(id=event_id, nom=nom, competition=competition, date=body.date))
    return {
        "id": event_id,
        "nom": nom,
        "competition": competition,
        "date": body.date.isoformat(),
        "videos": 0,
    }


@router.get("/events", dependencies=[Depends(check_key)])
def list_events():
    """Liste les événements avec le nombre de vidéos."""
    with Session() as session:
        counts = dict(
            session.execute(
                select(Video.event_id, func.count(Video.id)).group_by(Video.event_id)
            ).all()
        )
        volumes = dict(
            session.execute(
                select(Video.event_id, func.count(Comment.id))
                .join(Comment, Comment.video_id == Video.id)
                .group_by(Video.event_id)
            ).all()
        )
        attente = dict(
            session.execute(
                select(Video.event_id, func.count(Comment.id))
                .join(Comment, Comment.video_id == Video.id)
                .where(*a_analyser_filtre())
                .group_by(Video.event_id)
            ).all()
        )
        events = session.scalars(select(Event).order_by(Event.date.desc())).all()
        return [
            event_to_dict(
                event,
                counts.get(event.id, 0),
                {
                    "commentaires": volumes.get(event.id, 0),
                    "a_analyser": attente.get(event.id, 0),
                },
            )
            for event in events
        ]


@router.post("/events/{event_id}/videos", dependencies=[Depends(check_key)])
def add_video(event_id: str, body: VideoIn):
    """Ajoute une vidéo YouTube à un événement."""
    try:
        video_id = youtube.extract_video_id(body.url)
    except ValueError as error:
        raise HTTPException(422, str(error))
    titre, chaine = body.titre, body.chaine
    with Session.begin() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "Événement inconnu")
    if (not titre or not chaine) and config.YOUTUBE_API_KEY:
        try:
            info = youtube.get_video_info(video_id, config.YOUTUBE_API_KEY)
        except httpx.HTTPError:
            info = {}
        titre = titre or info.get("titre", "")
        chaine = chaine or info.get("chaine", "")
    with Session.begin() as session:
        video = session.get(Video, video_id)
        if video and video.event_id != event_id:
            raise HTTPException(
                409, f"Cette vidéo est déjà suivie dans un autre match : {video.event_id}"
            )
        if video:
            video.source_type = body.source_type
            video.titre = titre or video.titre
            video.chaine = chaine or video.chaine
            video.statut = "nouveau"
        else:
            session.add(
                Video(
                    id=video_id,
                    event_id=event_id,
                    titre=titre,
                    chaine=chaine,
                    source_type=body.source_type,
                    statut="nouveau",
                )
            )
    return {
        "id": video_id,
        "event_id": event_id,
        "source_type": body.source_type,
        "titre": titre,
        "chaine": chaine,
    }


@router.patch("/events/{event_id}", dependencies=[Depends(check_key)])
def update_event(event_id: str, body: EvenementModifie):
    """Modifie le nom, la compétition ou la date d'un match ; l'identifiant reste."""
    try:
        with Session() as session:
            return gestion.modifier(session, event_id, body.nom, body.competition, body.jour)
    except LookupError:
        raise HTTPException(404, "Événement inconnu")
    except ValueError as error:
        raise HTTPException(422, str(error))


@router.delete("/events/{event_id}", dependencies=[Depends(check_key)])
def delete_event(event_id: str, confirmer: str = ""):
    """Supprime un match.

    Un match vide part directement. Un match qui a des données n'est effacé, avec
    tout son contenu, que si ``confirmer`` reprend son identifiant.
    """
    try:
        with Session() as session:
            return gestion.supprimer(session, event_id, tout=confirmer == event_id)
    except LookupError:
        raise HTTPException(404, "Événement inconnu")
    except gestion.Refus as error:
        raise HTTPException(409, f"Suppression refusée : {error}")


@router.get("/events/{event_id}/videos", dependencies=[Depends(check_key)])
def list_videos(event_id: str):
    """Liste les vidéos d'un événement, avec leurs commentaires en base."""
    with Session() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "Événement inconnu")
        videos = session.scalars(
            select(Video).where(Video.event_id == event_id).order_by(Video.id)
        ).all()
        volumes = dict(
            session.execute(
                select(Comment.video_id, func.count(Comment.id))
                .where(Comment.video_id.in_([video.id for video in videos]))
                .group_by(Comment.video_id)
            ).all()
        )
        return [
            {
                "id": video.id,
                "titre": video.titre,
                "chaine": video.chaine,
                "source_type": video.source_type,
                "statut": video.statut,
                "commentaires": volumes.get(video.id, 0),
                "retirable": not gestion.figee_dans_gold(event_id, video.id),
            }
            for video in videos
        ]


@router.delete("/videos/{video_id}", dependencies=[Depends(check_key)])
def delete_video(video_id: str):
    """Retire une vidéo et ses commentaires, puis réécrit le gold du match."""
    try:
        with Session() as session:
            return gestion.retirer_video(session, video_id)
    except LookupError:
        raise HTTPException(404, "Vidéo inconnue")
    except (gestion.Refus, ValueError) as error:
        raise HTTPException(409, f"Retrait refusé : {error}")


@router.post("/events/{event_id}/import", dependencies=[Depends(check_key)])
def import_event(event_id: str):
    """Collecte les commentaires d'un événement avec les étapes du pipeline.

    L'interface suit le même chemin que la commande ``app.pipeline.run`` : bronze
    du jour remplacé, silver réécrit depuis le bronze, langue détectée, répétitions
    marquées, puis gold réécrit. Rien n'est purgé : la purge reste une commande à
    part. Le ton et les thèmes se calculent ensuite avec les étapes d'analyse.
    """
    if not config.YOUTUBE_API_KEY:
        raise HTTPException(503, "YOUTUBE_API_KEY absente : l'import ne peut pas lire YouTube")
    with Session.begin() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "Événement inconnu")
        videos = run.collecter(session, event_id, config.YOUTUBE_API_KEY)
        run.etape_silver(session, event_id)
        run.etape_repetition(session, event_id)
        a_analyser = (
            session.query(Comment)
            .join(Comment.video)
            .filter(Video.event_id == event_id, *a_analyser_filtre())
            .count()
        )
    # Le gold s'écrit après la validation de la base : un refus ne défait pas la collecte.
    with Session() as session:
        try:
            gold.write_gold(session, event_id)
            gold_ecrit = None
        except ValueError as error:
            gold_ecrit = str(error)
    return {
        "evenement": event_id,
        "videos": videos,
        "a_analyser": a_analyser,
        "gold": "écrit" if gold_ecrit is None else f"non écrit : {gold_ecrit}",
    }


@router.post("/events/{event_id}/analyse", status_code=202, dependencies=[Depends(check_key)])
def start_analysis(event_id: str):
    """Lance l'analyse d'un événement en tâche de fond : répétitions, ton, thèmes, gold.

    Une seule analyse tourne à la fois : une deuxième demande reçoit 409.
    L'avancement se lit avec GET sur la même adresse.
    """
    with Session() as session:
        if not session.get(Event, event_id):
            raise HTTPException(404, "Événement inconnu")
    try:
        return analyse.lancer(event_id)
    except RuntimeError as error:
        raise HTTPException(409, str(error))


@router.get("/events/{event_id}/analyse", dependencies=[Depends(check_key)])
def analysis_status(event_id: str):
    """Donne l'état de la dernière analyse : étape, avancement, résultat ou erreur."""
    return analyse.etat(event_id)


@router.get("/events/{event_id}/stats", dependencies=[Depends(check_key)])
def event_stats(event_id: str, tranche: int = TRANCHE_DEFAUT):
    """Donne le ton global, par vidéo et par tranche de N minutes, depuis la base.

    C'est la vue d'exploitation : elle suit la base vivante, au commentaire près,
    pour contrôler une collecte ou une analyse avant l'écriture du gold.
    """
    if tranche < 1 or tranche > 1440:
        raise HTTPException(422, "Tranche attendue entre 1 et 1440 minutes")
    with Session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise HTTPException(404, "Événement inconnu")
        videos, rows = event_rows(session, event_id)
        by_video = []
        for video in videos:
            own = [row for row in rows if row.video_id == video.id]
            by_video.append(
                {
                    "video_id": video.id,
                    "titre": video.titre,
                    "chaine": video.chaine,
                    "source_type": video.source_type,
                    "statut": video.statut,
                    **tableau.count_rows(own),
                }
            )
        return {
            "evenement": event_to_dict(event, len(videos)),
            **tableau.count_rows(rows),
            "par_video": by_video,
            "tranche_minutes": tranche,
            "evolution": tableau.sentiment_evolution(rows, tranche),
        }


@router.get("/events/{event_id}/dashboard", dependencies=[Depends(check_key)])
def event_dashboard(event_id: str, tranche: int = TRANCHE_DEFAUT):
    """Donne tout ce qu'affiche le tableau de bord d'un événement, en un appel.

    Les chiffres viennent du gold : ils restent après la purge des textes. Seuls
    les exemples de commentaires (priorité et thème « autre ») viennent de la base,
    tant que leurs textes y sont conservés. Le gold est horaire : la tranche est un
    multiple de 60 minutes.
    """
    if tranche < 60 or tranche > 1440 or tranche % 60:
        raise HTTPException(422, "Tranche attendue en heures pleines, de 60 à 1440 minutes")
    with Session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise HTTPException(404, "Événement inconnu")
        videos, rows = event_rows(session, event_id)
        return tableau.tableau_de_bord(event_to_dict(event, len(videos)), videos, rows, tranche)


@router.get("/saison", dependencies=[Depends(check_key)])
def season():
    """Compare les matchs entre eux et suit chaque nom cité d'un match à l'autre.

    Tout vient du gold : la vue de saison reste complète après la purge des textes.
    Un match sans gold n'y figure pas. Un nom n'est suivi qu'à partir de
    ``entites.MINIMUM`` commentaires sûrs dans au moins un match.
    """
    with Session() as session:
        events = list(session.scalars(select(Event).order_by(Event.date, Event.id)))
    return tableau.saison(events)


@router.post("/lab", dependencies=[Depends(check_key)])
def lab(body: LabIn):
    """Analyse un commentaire tapé à la main, étape par étape, sans rien écrire."""
    if not body.texte.strip():
        raise HTTPException(422, "Texte vide")
    return laboratoire.analyser(body.texte)


@router.get("/annotation/suivant", dependencies=[Depends(check_key)])
def next_annotation(
    annotateur: Literal["1", "2"], langue: str | None = None, exclure: str = ""
):
    """Donne le prochain commentaire à annoter, sans le ton du modèle.

    ``exclure`` liste, séparés par des virgules, les commentaires passés.
    """
    if langue and langue not in LANGUES:
        raise HTTPException(422, "Langue attendue : fr, en ou ar")
    with Session() as session:
        return {
            "commentaire": annotation_humaine.suivant(
                session, annotateur, langue, {i for i in exclure.split(",") if i}
            ),
            "bilan": annotation_humaine.bilan(session),
        }


@router.post("/annotation", dependencies=[Depends(check_key)])
def save_annotation(body: AnnotationIn):
    """Enregistre le ton donné par un annotateur ; une nouvelle réponse remplace l'ancienne."""
    with Session.begin() as session:
        try:
            annotation_humaine.enregistrer(
                session, body.comment_id, body.annotateur, body.ton, body.ironie, body.doute
            )
        except ValueError as error:
            raise HTTPException(422, str(error))
    with Session() as session:
        return annotation_humaine.bilan(session)


@router.get("/annotation/bilan", dependencies=[Depends(check_key)])
def annotation_summary():
    """Avancement de l'annotation : volumes, accord entre annotateurs, jeu retenu."""
    with Session() as session:
        return annotation_humaine.bilan(session)


@router.get("/modeles", dependencies=[Depends(check_key)])
def list_models():
    """Modèle de ton actif et modèles entraînés du registre, avec leur décision."""
    path = Path(config.MODELS_DIR) / "registre.json"
    registre = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    return {
        "actif": config.SENTIMENT_MODEL,
        "seuil": config.SEUIL_CONFIANCE,
        "registre": [
            {
                "version": item["version"],
                "cree_le": item["cree_le"],
                "base": item["base"],
                "test_v1": {
                    nom: {"macro_f1": mesure["macro_f1"], "fautes_graves": mesure["fautes_graves"]}
                    for nom, mesure in item["test_v1"].items()
                },
                "decision": item["decision"],
            }
            for item in reversed(registre)
        ],
    }


@router.get("/videos/{video_id}/comments", dependencies=[Depends(check_key)])
def list_comments(
    video_id: str,
    langue: str | None = None,
    sentiment: str | None = None,
    limite: int | None = None,
):
    """Liste les commentaires d'une vidéo, avec des filtres facultatifs."""
    if limite is not None and (limite < 1 or limite > 1000):
        raise HTTPException(422, "Limite attendue entre 1 et 1000")
    query = (
        select(Comment)
        .where(Comment.video_id == video_id)
        .order_by(Comment.published_at)
    )
    if langue:
        query = query.where(Comment.langue == langue)
    if sentiment:
        query = query.where(Comment.sentiment == sentiment)
    if limite:
        query = query.limit(limite)
    with Session() as session:
        rows = session.scalars(query).all()
        return [
            {
                "id": row.id,
                "texte": row.texte,
                "published_at": row.published_at,
                "langue": row.langue,
                "repetitif": row.repetitif,
                "sentiment": row.sentiment,
                "theme": row.theme,
                "origine": row.origine,
            }
            for row in rows
        ]
