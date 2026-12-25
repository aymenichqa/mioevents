"""Calculs du tableau de bord et de la saison, à partir de la base ou du gold.

Les routes de l'API ne font que lire les données et appeler ces fonctions. Les
compteurs suivent les classes du gold : un commentaire incertain compte dans les
analysés mais pas dans le ton ; les répétitifs et les hors périmètre forment le
bruit. Tous les pourcentages portent sur les commentaires sûrs.
"""

from datetime import datetime, timezone

from app.core import config
from app.core.config import TONS
from app.pipeline import gold
from app.services import entites, terms, themes

PRIORITE_MAX = 5


def empty_counts() -> dict:
    """Compteurs vides : total, analysés, sûrs, incertains, bruit et ton."""
    return {
        "total": 0,
        "analyses": 0,
        "surs": 0,
        "incertains": 0,
        "hors_perimetre": 0,
        "repetitifs": 0,
        "sentiment": {name: 0 for name in TONS} | {"non_analyse": 0},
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


def floor_moment(moment: datetime, minutes: int) -> datetime:
    """Ramène une date au début de sa tranche de N minutes, en UTC.

    Les tranches partent de minuit UTC : une tranche de 60 minutes commence à
    l'heure pleine, une tranche de 1440 minutes à minuit.
    """
    pas = minutes * 60
    secondes = int(gold.utc(moment).timestamp()) // pas * pas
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


def priority_rows(rows, seuil: float) -> list[dict]:
    """Choisit les commentaires négatifs les plus confiants, sans nom d'auteur."""
    negatifs = [row for row in rows if gold.classe(row, seuil) == "negatif"]
    negatifs.sort(
        key=lambda row: (
            row.sentiment_score if row.sentiment_score is not None else 0.0,
            gold.utc(row.published_at).timestamp(),
        ),
        reverse=True,
    )
    return [
        {
            "id": row.id,
            "texte": row.texte,
            "published_at": gold.utc(row.published_at).isoformat(),
            "langue": row.langue,
            "video_id": row.video_id,
            "score": round(100 * (row.sentiment_score or 0.0)),
            "lien": video_link(row.video_id, row.id),
        }
        for row in negatifs[:PRIORITE_MAX]
    ]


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


def par_video(videos, ton: list[dict]) -> list[dict]:
    """Compteurs du gold vidéo par vidéo, avec le lien YouTube de chacune."""
    return [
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


def tableau_de_bord(evenement: dict, videos, rows, tranche: int) -> dict:
    """Assemble tout ce qu'affiche le tableau de bord d'un événement.

    Les chiffres viennent du gold : ils restent après la purge des textes. Seuls
    les exemples de commentaires (priorité et thème « autre ») viennent des
    commentaires encore en base, ``rows``.
    """
    event_id = evenement["id"]
    donnees = gold.read_gold(event_id)
    calcul = gold_calcul(donnees["couverture"])
    seuil = calcul["seuil"] if calcul else config.SEUIL_CONFIANCE
    ton = donnees["ton"]
    couverture = donnees["couverture"]
    perimetre = gold_counts(ton)
    themes_surs = (
        (ligne["theme"], ligne["classe"], ligne["commentaires"])
        for ligne in ton
        if ligne["classe"] in TONS
    )
    return {
        "evenement": evenement,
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
        "videos": par_video(videos, ton),
        "priorite": priority_rows(rows, seuil),
        "termes": terms.rank_terms(*donnees["termes"]),
        "entites": entites.rank_entities(donnees["entites"], event_id),
        "themes": themes.summary_from_counts(
            themes_surs, themes.examples_autre(terms.kept_rows(rows, seuil))
        ),
    }


def saison(events) -> dict:
    """Compare les matchs entre eux et suit chaque nom cité d'un match à l'autre.

    Tout vient du gold : la saison reste complète après la purge des textes. Un
    match sans gold n'y figure pas. Un nom n'est suivi qu'à partir de
    ``entites.MINIMUM`` commentaires sûrs dans au moins un match.
    """
    matchs, suivis = [], {}
    for event in events:
        donnees = gold.read_gold(event.id)
        if not donnees["partitions"]:
            continue
        matchs.append(
            {
                "id": event.id,
                "nom": event.nom,
                "competition": event.competition,
                "date": event.date.isoformat(),
                **indicateurs(gold_counts(donnees["ton"])),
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
