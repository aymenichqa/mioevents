"""Routes de l'API : événements, vidéos, import, statistiques et tableau de bord."""

import json
import re
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core import config
from app.db.database import Comment, Event, Session, Video
from app.modele import annotation as annotation_humaine
from app.pipeline import analyse, gold, run
from app.services import entites, laboratoire, terms, themes, youtube

router = APIRouter()

SourceType = Literal["resume", "reactions", "conference", "rediffusion", "autre"]

# Les commentaires réels d'un match s'étalent sur une journée :
# une tranche d'une heure laisse chaque tranche remplie.
TRANCHE_DEFAUT = 60
PRIORITE_MAX = 5


def check_key(x_api_key: str = Header(default="")) -> None:
    """Refuse la requête si la clé d'accès d'en-tête ne correspond pas."""
    if not config.APP_API_KEY or x_api_key != config.APP_API_KEY:
        raise HTTPException(401, "Clé API manquante ou incorrecte")


def build_event_id(competition: str, day: date, equipe_a: str, equipe_b: str) -> str:
    """Construit l'identifiant competition-date-equipeA-equipeB."""
    raw = f"{competition}-{day.isoformat()}-{equipe_a}-{equipe_b}"
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


class EventIn(BaseModel):
    """Corps de POST /events."""

    nom: str
    competition: str
    date: date
    equipe_a: str
    equipe_b: str
    suivi: bool = False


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


class VideoIn(BaseModel):
    """Corps de POST /events/{id}/videos."""

    url: str
    source_type: SourceType = "autre"
    titre: str = ""
    chaine: str = ""


SENTIMENTS = ("positif", "neutre", "negatif")
LANGUES = ("fr", "en", "ar")


def empty_counts() -> dict:
    """Compteurs vides : total, analysés, sûrs, incertains, bruit et ton."""
    return {
        "total": 0,
        "analyses": 0,
        "surs": 0,
        "incertains": 0,
        "hors_perimetre": 0,
        "repetitifs": 0,
        "sentiment": {name: 0 for name in SENTIMENTS} | {"non_analyse": 0},
    }


def add_classe(counts: dict, classe: str, nombre: int = 1) -> None:
    """Ajoute des commentaires d'une classe aux compteurs.

    Un commentaire incertain (score sous le seuil de confiance) compte dans les
    analysés, mais ne donne aucun point au ton : il sort du baromètre et de la
    part de négatif. Les répétitifs et les hors périmètre ne sont pas analysés.
    """
    counts["total"] += nombre
    if classe == "repetitif":
        counts["repetitifs"] += nombre
    elif classe == "hors_perimetre":
        counts["hors_perimetre"] += nombre
    elif classe == "non_analyse":
        counts["sentiment"]["non_analyse"] += nombre
    else:
        counts["analyses"] += nombre
        if classe == "incertain":
            counts["incertains"] += nombre
        else:
            counts["surs"] += nombre
            counts["sentiment"][classe] += nombre


def add_to_counts(counts: dict, row) -> None:
    """Ajoute un commentaire de la base aux compteurs, selon sa classe."""
    add_classe(counts, gold.classe(row, config.SEUIL_CONFIANCE))


def count_rows(rows) -> dict:
    """Compte un ensemble de commentaires."""
    counts = empty_counts()
    for row in rows:
        add_to_counts(counts, row)
    return counts


def percent(part: int, total: int) -> float:
    """Donne un pourcentage arrondi à un dixième ; zéro si le total est nul."""
    return round(100 * part / total, 1) if total else 0.0


moment_of = gold.utc


def floor_moment(moment: datetime, minutes: int) -> datetime:
    """Ramène une date au début de sa tranche de N minutes, en UTC.

    Les tranches partent de minuit UTC : une tranche de 60 minutes commence à
    l'heure pleine, une tranche de 1440 minutes à minuit.
    """
    pas = minutes * 60
    secondes = int(moment_of(moment).timestamp()) // pas * pas
    return datetime.fromtimestamp(secondes, tz=timezone.utc)


def sentiment_evolution(rows, minutes: int) -> list[dict]:
    """Groupe les commentaires par tranche de N minutes, tranches vides omises."""
    buckets: dict[datetime, dict] = {}
    for row in rows:
        start = floor_moment(row.published_at, minutes)
        bucket = buckets.setdefault(start, {"debut": start.isoformat(), **empty_counts()})
        add_to_counts(bucket, row)
    return [buckets[start] for start in sorted(buckets)]


def video_link(video_id: str, comment_id: str | None = None) -> str:
    """Construit le lien YouTube d'une vidéo, ou d'un commentaire précis."""
    link = f"https://www.youtube.com/watch?v={video_id}"
    if comment_id:
        link += f"&lc={comment_id}"
    return link


def event_to_dict(event: Event, videos: int, comptes: dict | None = None) -> dict:
    """Sérialise un événement pour l'API, avec ses volumes s'ils sont donnés."""
    donnees = {
        "id": event.id,
        "nom": event.nom,
        "competition": event.competition,
        "date": event.date.isoformat(),
        "suivi": event.suivi,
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


def priority_rows(rows, seuil: float) -> list[dict]:
    """Choisit les commentaires négatifs les plus confiants, sans nom d'auteur."""
    negatifs = [row for row in rows if gold.classe(row, seuil) == "negatif"]
    negatifs.sort(
        key=lambda row: (
            row.sentiment_score if row.sentiment_score is not None else 0.0,
            moment_of(row.published_at).timestamp(),
        ),
        reverse=True,
    )
    return [
        {
            "id": row.id,
            "texte": row.texte,
            "published_at": moment_of(row.published_at).isoformat(),
            "langue": row.langue,
            "video_id": row.video_id,
            "score": round(100 * (row.sentiment_score or 0.0)),
            "lien": video_link(row.video_id, row.id),
        }
        for row in negatifs[:PRIORITE_MAX]
    ]


@router.post("/events", dependencies=[Depends(check_key)])
def create_event(body: EventIn):
    """Crée un événement et renvoie son identifiant."""
    event_id = build_event_id(body.competition, body.date, body.equipe_a, body.equipe_b)
    with Session.begin() as session:
        if session.get(Event, event_id):
            raise HTTPException(409, "Événement déjà présent")
        session.add(
            Event(
                id=event_id,
                nom=body.nom,
                competition=body.competition,
                date=body.date,
                suivi=body.suivi,
            )
        )
    return {
        "id": event_id,
        "nom": body.nom,
        "competition": body.competition,
        "date": body.date.isoformat(),
        "suivi": body.suivi,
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
        if video:
            video.event_id = event_id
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
                    **count_rows(own),
                }
            )
        return {
            "evenement": event_to_dict(event, len(videos)),
            **count_rows(rows),
            "par_video": by_video,
            "tranche_minutes": tranche,
            "evolution": sentiment_evolution(rows, tranche),
        }


def gold_evolution(ton: list[dict], minutes: int) -> list[dict]:
    """Groupe les lignes horaires du gold par tranche de N minutes, tranches vides omises."""
    buckets: dict[datetime, dict] = {}
    for ligne in ton:
        start = floor_moment(datetime.fromisoformat(ligne["heure"]), minutes)
        bucket = buckets.setdefault(start, {"debut": start.isoformat(), **empty_counts()})
        add_classe(bucket, ligne["classe"], ligne["commentaires"])
    return [buckets[start] for start in sorted(buckets)]


def gold_counts(ton: list[dict]) -> dict:
    """Additionne les lignes du gold en compteurs."""
    counts = empty_counts()
    for ligne in ton:
        add_classe(counts, ligne["classe"], ligne["commentaires"])
    return counts


def gold_calcul(couverture: list[dict]) -> dict | None:
    """Réglages du dernier calcul du gold, et tous les modèles de ton utilisés."""
    if not couverture:
        return None
    dernier = max(couverture, key=lambda ligne: ligne["ecrit_le"])
    return {
        "ecrit_le": dernier["ecrit_le"],
        "modele_ton": dernier["modele_ton"],
        "modele_themes": dernier["modele_themes"],
        "seuil": dernier["seuil"],
        "modeles_ton": sorted({ligne["modele_ton"] for ligne in couverture}),
    }


def indicateurs(perimetre: dict) -> dict:
    """Indicateurs de tête d'un ensemble de compteurs : baromètre, négatif, bruit."""
    surs = perimetre["surs"]
    positif = perimetre["sentiment"]["positif"]
    negatif = perimetre["sentiment"]["negatif"]
    return {
        "analyses": perimetre["analyses"],
        "surs": surs,
        "incertains": perimetre["incertains"],
        "barometre": percent(positif - negatif, surs),
        "part_negatif": percent(negatif, surs),
        "bruit": perimetre["repetitifs"] + perimetre["hors_perimetre"],
    }


def theme_negatif(ton: list[dict]) -> dict | None:
    """Thème qui concentre le plus de commentaires négatifs sûrs, hors « autre »."""
    compte: dict[str, int] = {}
    total = 0
    for ligne in ton:
        if ligne["classe"] != "negatif":
            continue
        total += ligne["commentaires"]
        if ligne["theme"] and ligne["theme"] != "autre":
            compte[ligne["theme"]] = compte.get(ligne["theme"], 0) + ligne["commentaires"]
    if not compte:
        return None
    nom = max(sorted(compte), key=lambda theme: compte[theme])
    return {"nom": nom, "negatifs": compte[nom], "sur": total}


def classer_noms(lignes: list[dict], nombre: int) -> list[dict]:
    """Additionne des lignes de moments par nom et garde les plus négatifs."""
    cumul: dict[tuple[str, str], list[int]] = {}
    for ligne in lignes:
        valeurs = cumul.setdefault((ligne["nom"], ligne["type"]), [0, 0])
        valeurs[0] += ligne["commentaires"]
        valeurs[1] += ligne["negatifs"]
    noms = [
        {"nom": nom, "type": type_, "commentaires": n, "negatifs": neg}
        for (nom, type_), (n, neg) in cumul.items()
        if neg >= 2
    ]
    noms.sort(key=lambda item: (-item["negatifs"], -item["commentaires"], item["nom"]))
    return noms[:nombre]


def pic_negatif(ton: list[dict], moments: list[dict], minutes: int, videos: list) -> dict:
    """Trouve la tranche la plus négative et explique ce qui la porte.

    Une tranche n'est candidate qu'à partir de ``ALERTE_MIN`` commentaires sûrs :
    sous ce volume, une part de négatif ne veut rien dire. L'alerte se déclenche
    au-delà de ``ALERTE_PART`` % de négatif. L'explication donne le thème, les
    termes, les noms cités et la vidéo qui concentrent le négatif de la tranche.
    """
    regle = {"part": config.ALERTE_PART, "minimum": config.ALERTE_MIN}
    candidates = [
        tranche
        for tranche in gold_evolution(ton, minutes)
        if tranche["surs"] >= config.ALERTE_MIN
    ]
    if not candidates:
        return {"regle": regle, "tranche": None}
    pire = max(
        candidates,
        key=lambda t: (t["sentiment"]["negatif"] / t["surs"], t["sentiment"]["negatif"]),
    )
    debut = pire["debut"]

    def dans(heure: str) -> bool:
        """Vrai si l'heure du gold tombe dans la tranche du pic."""
        return floor_moment(datetime.fromisoformat(heure), minutes).isoformat() == debut

    ton_pic = [ligne for ligne in ton if dans(ligne["heure"])]
    moments_pic = [ligne for ligne in moments if dans(ligne["heure"])]
    par_video: dict[str, int] = {}
    for ligne in ton_pic:
        if ligne["classe"] == "negatif":
            par_video[ligne["video_id"]] = par_video.get(ligne["video_id"], 0) + ligne["commentaires"]
    titres = {video.id: video.titre or video.id for video in videos}
    video = max(sorted(par_video), key=lambda v: par_video[v]) if par_video else None
    part = percent(pire["sentiment"]["negatif"], pire["surs"])
    return {
        "regle": regle,
        "tranche": {
            "debut": debut,
            "minutes": minutes,
            "surs": pire["surs"],
            "negatifs": pire["sentiment"]["negatif"],
            "part_negatif": part,
            "alerte": part > config.ALERTE_PART,
            "theme": theme_negatif(ton_pic),
            "termes": classer_noms([m for m in moments_pic if m["type"] == "terme"], 5),
            "noms": classer_noms([m for m in moments_pic if m["type"] != "terme"], 3),
            "video": (
                {"video_id": video, "titre": titres.get(video, video), "negatifs": par_video[video]}
                if video
                else None
            ),
        },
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
        donnees = gold.read_gold(event_id)
        calcul = gold_calcul(donnees["couverture"])
        seuil = calcul["seuil"] if calcul else config.SEUIL_CONFIANCE
        ton = donnees["ton"]
        perimetre = gold_counts(ton)
        by_video = [
            {
                "video_id": video.id,
                "titre": video.titre,
                "chaine": video.chaine,
                "source_type": video.source_type,
                "statut": video.statut,
                "lien": video_link(video.id),
                **gold_counts([ligne for ligne in ton if ligne["video_id"] == video.id]),
            }
            for video in videos
        ]
        couverture = donnees["couverture"]
        surs_textes = terms.kept_rows(rows, seuil)
        themes_surs = (
            (ligne["theme"], ligne["classe"], ligne["commentaires"])
            for ligne in ton
            if ligne["classe"] in SENTIMENTS
        )
        return {
            "evenement": event_to_dict(event, len(videos)),
            "actualise_le": max((ligne["actualise"] for ligne in couverture), default=None),
            "premier_commentaire": min((ligne["premier"] for ligne in couverture), default=None),
            "dernier_commentaire": max((ligne["dernier"] for ligne in couverture), default=None),
            "fuseau": config.FUSEAU,
            "seuil_confiance": seuil,
            "calcul": calcul,
            "conservation": {
                "partitions": donnees["partitions"],
                "figees": donnees["figees"],
                "textes_en_base": len(rows),
                "jours": config.PURGE_DAYS,
            },
            "indicateurs": indicateurs(perimetre),
            "perimetre": perimetre,
            "tranche_minutes": tranche,
            "evolution": gold_evolution(ton, tranche),
            "pic": pic_negatif(ton, donnees["moments"], tranche, videos),
            "videos": by_video,
            "priorite": priority_rows(rows, seuil),
            "termes": terms.rank_terms(*donnees["termes"]),
            "entites": entites.rank_entities(donnees["entites"], event_id),
            "themes": themes.summary_from_counts(
                themes_surs, themes.examples_autre(surs_textes)
            ),
        }


@router.get("/saison", dependencies=[Depends(check_key)])
def season():
    """Compare les matchs entre eux et suit chaque nom cité d'un match à l'autre.

    Tout vient du gold : la vue de saison reste complète après la purge des textes.
    Un match sans gold n'y figure pas. Un nom n'est suivi qu'à partir de
    ``entites.MINIMUM`` commentaires sûrs dans au moins un match.
    """
    with Session() as session:
        events = list(session.scalars(select(Event).order_by(Event.date, Event.id)))
    matchs, suivis = [], {}
    for event in events:
        donnees = gold.read_gold(event.id)
        if not donnees["partitions"]:
            continue
        perimetre = gold_counts(donnees["ton"])
        matchs.append(
            {
                "id": event.id,
                "nom": event.nom,
                "competition": event.competition,
                "date": event.date.isoformat(),
                **indicateurs(perimetre),
                "theme_negatif": theme_negatif(donnees["ton"]),
            }
        )
        for ligne in donnees["entites"]:
            nom = suivis.setdefault(
                ligne["nom"], {"nom": ligne["nom"], "type": ligne["type"], "matchs": {}}
            )
            nom["matchs"][event.id] = {
                "commentaires": ligne["commentaires"],
                "negatifs": ligne["negatifs"],
            }
    noms = [
        nom
        for nom in suivis.values()
        if any(m["commentaires"] >= entites.MINIMUM for m in nom["matchs"].values())
    ]
    noms.sort(
        key=lambda nom: (
            -len(nom["matchs"]),
            -sum(m["commentaires"] for m in nom["matchs"].values()),
            nom["nom"],
        )
    )
    return {"matchs": matchs, "noms": noms, "minimum": entites.MINIMUM}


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
