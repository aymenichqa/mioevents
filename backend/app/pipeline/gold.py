"""Couche gold : les résultats d'analyse d'un événement, gardés après la purge des textes.

Organisation des fichiers ::

    data/gold/<evenement>/
        evenement.json                 l'événement et ses vidéos
        collecte=AAAA-MM-JJ/           une partition par jour de collecte
            ton.parquet                commentaires par heure, vidéo, langue, thème et classe
            termes.parquet             termes, avec leurs commentaires et leurs négatifs
            entites.parquet            entités citées, avec leurs commentaires et négatifs
            moments.parquet            par heure : termes et entités des commentaires négatifs
            couverture.parquet         par vidéo : volume, période, modèles et seuil
            etiquettes.parquet         ton, score et thème par commentaire
    data/gold/journal.jsonl            une ligne par écriture du gold

Aucun fichier gold ne contient de texte de commentaire. Seul ``etiquettes.parquet``
garde des identifiants de commentaires : il sert à reconstruire la base, et la purge
le retire avec les textes, au bout de 30 jours. Une partition sans étiquettes est
**figée** : ses agrégats ne sont plus jamais réécrits, et le tableau de bord continue
de les afficher.

Une partition dont le jour a encore des commentaires en base est réécrite à chaque
passage. Une partition non figée dont le jour n'a plus de commentaire est retirée :
ses commentaires ont changé de jour de collecte. Pour qu'une vidéo réimportée ne soit
pas comptée deux fois, les commentaires publiés avant le dernier commentaire d'une
partition figée de la même vidéo sont écartés des agrégats.
"""

import argparse
import json
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import select

from app.core import config
from app.db.database import Comment, Event, Session, Video, database_name, init_db
from app.pipeline import silver
from app.services import entites, terms, themes

LANGUES = ("fr", "en", "ar")
SENTIMENTS = ("positif", "neutre", "negatif")
CLASSES = (*SENTIMENTS, "incertain", "non_analyse", "repetitif", "hors_perimetre")
PREFIXE = "collecte="

TON = pa.schema(
    [
        ("heure", pa.string()),
        ("video_id", pa.string()),
        ("langue", pa.string()),
        ("theme", pa.string()),
        ("classe", pa.string()),
        ("commentaires", pa.int64()),
    ]
)
TERMES = pa.schema(
    [("terme", pa.string()), ("commentaires", pa.int64()), ("negatifs", pa.int64())]
)
ENTITES = pa.schema(
    [
        ("nom", pa.string()),
        ("type", pa.string()),
        ("commentaires", pa.int64()),
        ("negatifs", pa.int64()),
    ]
)
MOMENTS = pa.schema(
    [
        ("heure", pa.string()),
        ("nom", pa.string()),
        ("type", pa.string()),
        ("commentaires", pa.int64()),
        ("negatifs", pa.int64()),
    ]
)
COUVERTURE = pa.schema(
    [
        ("video_id", pa.string()),
        ("commentaires", pa.int64()),
        ("premier", pa.string()),
        ("dernier", pa.string()),
        ("actualise", pa.string()),
        ("modele_ton", pa.string()),
        ("modele_themes", pa.string()),
        ("seuil", pa.float64()),
        ("ecrit_le", pa.string()),
    ]
)
ETIQUETTES = pa.schema(
    [
        ("id", pa.string()),
        ("video_id", pa.string()),
        ("sentiment", pa.string()),
        ("sentiment_score", pa.float64()),
        ("theme", pa.string()),
    ]
)
TABLES = {
    "ton": TON,
    "termes": TERMES,
    "entites": ENTITES,
    "moments": MOMENTS,
    "couverture": COUVERTURE,
    "etiquettes": ETIQUETTES,
}


def utc(moment: datetime) -> datetime:
    """Ramène une date en UTC, même si la base la rend sans fuseau."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def classe(row, seuil: float) -> str:
    """Donne la classe d'un commentaire, dans l'ordre des règles du tableau de bord.

    Répétitif d'abord, puis hors périmètre (langue autre que fr, en ou ar), puis
    non analysé, incertain si le score est sous le seuil, sinon son ton.
    """
    if row.repetitif:
        return "repetitif"
    if row.langue not in LANGUES:
        return "hors_perimetre"
    if row.sentiment not in SENTIMENTS:
        return "non_analyse"
    if row.sentiment_score is not None and row.sentiment_score < seuil:
        return "incertain"
    return row.sentiment


def gold_root() -> Path:
    """Dossier de la couche gold."""
    return Path(config.DATA_DIR) / "gold"


def event_dir(event_id: str) -> Path:
    """Dossier gold d'un événement."""
    return gold_root() / event_id


def partitions(event_id: str) -> dict[str, Path]:
    """Donne les partitions d'un événement, par jour de collecte, dans l'ordre."""
    dossier = event_dir(event_id)
    if not dossier.exists():
        return {}
    return {
        path.name.removeprefix(PREFIXE): path
        for path in sorted(dossier.glob(f"{PREFIXE}*"))
        if path.is_dir()
    }


def is_frozen(path: Path) -> bool:
    """Vrai si la partition a perdu ses étiquettes : la purge l'a figée."""
    return not (path / "etiquettes.parquet").exists()


def write_table(path: Path, rows: list[dict], schema: pa.Schema) -> None:
    """Écrit une table Parquet, même vide, avec son schéma."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)


def read_table(path: Path) -> list[dict]:
    """Lit une table Parquet, ou renvoie une liste vide si le fichier manque."""
    if not path.exists():
        return []
    return pq.read_table(path).to_pylist()


def heure_of(moment: datetime) -> str:
    """Début de l'heure UTC d'une date, au format ISO."""
    return utc(moment).replace(minute=0, second=0, microsecond=0).isoformat()


def ton_rows(rows, seuil: float) -> list[dict]:
    """Compte les commentaires par heure, vidéo, langue, thème et classe."""
    compte: Counter = Counter()
    for row in rows:
        cle = (
            heure_of(row.published_at),
            row.video_id,
            row.langue or "",
            row.theme or "",
            classe(row, seuil),
        )
        compte[cle] += 1
    return [
        dict(zip(("heure", "video_id", "langue", "theme", "classe"), cle), commentaires=n)
        for cle, n in sorted(compte.items())
    ]


def moments_rows(rows, seuil: float, event_id: str) -> list[dict]:
    """Compte, heure par heure, les termes et les entités des commentaires sûrs.

    Sert à expliquer un pic de négatif : quels mots et quels noms reviennent dans
    l'heure où le négatif monte. Seuls les termes et les noms cités au moins une
    fois dans un commentaire négatif sont gardés : les autres n'expliquent rien.
    """
    stopwords = terms.load_stopwords()
    index = entites.entity_index(entites.load_entities(event_id))
    types = {nom: type_ for nom, type_, _ in index}
    compte: dict[tuple[str, str, str], list[int]] = {}
    for row in terms.kept_rows(rows, seuil):
        heure = heure_of(row.published_at)
        negatif = row.sentiment == "negatif"
        noms = [(terme, "terme") for terme in terms.terms_of(row.texte, stopwords)]
        noms += [(nom, types[nom]) for nom in entites.find_entities(row.texte, index)]
        for nom, type_ in noms:
            cumul = compte.setdefault((heure, nom, type_), [0, 0])
            cumul[0] += 1
            cumul[1] += negatif
    return [
        {"heure": heure, "nom": nom, "type": type_, "commentaires": n, "negatifs": neg}
        for (heure, nom, type_), (n, neg) in sorted(compte.items())
        if neg
    ]


def couverture_rows(rows, seuil: float, ecrit_le: str) -> list[dict]:
    """Résume chaque vidéo de la partition : volume, période et réglages du calcul."""
    par_video: dict[str, list] = {}
    for row in rows:
        par_video.setdefault(row.video_id, []).append(row)
    modele_themes = themes.load_config()["modele"]
    lignes = []
    for video_id, own in sorted(par_video.items()):
        publies = [utc(row.published_at) for row in own]
        lignes.append(
            {
                "video_id": video_id,
                "commentaires": len(own),
                "premier": min(publies).isoformat(),
                "dernier": max(publies).isoformat(),
                "actualise": max(utc(row.fetched_at) for row in own).isoformat(),
                "modele_ton": config.SENTIMENT_MODEL,
                "modele_themes": modele_themes,
                "seuil": seuil,
                "ecrit_le": ecrit_le,
            }
        )
    return lignes


def silver_ids(event_id: str) -> set[str]:
    """Identifiants des commentaires du silver d'un événement."""
    ids = set()
    for path in (Path(config.DATA_DIR) / "silver" / event_id).glob("*.parquet"):
        ids.update(row["id"] for row in silver.read_rows(path))
    return ids


def watermarks(figees: dict[str, Path]) -> dict[str, datetime]:
    """Dernier commentaire déjà compté par vidéo, dans les partitions figées."""
    marques: dict[str, datetime] = {}
    for path in figees.values():
        for ligne in read_table(path / "couverture.parquet"):
            dernier = datetime.fromisoformat(ligne["dernier"])
            if ligne["video_id"] not in marques or dernier > marques[ligne["video_id"]]:
                marques[ligne["video_id"]] = dernier
    return marques


def write_partition(
    path: Path, rows: list, comptes: list, event_id: str, seuil: float, ecrit_le: str
) -> None:
    """Écrit les six tables d'une partition.

    ``rows`` sont tous les commentaires du jour, pour les étiquettes ; ``comptes``
    sont ceux qui entrent dans les agrégats.
    """
    commentaires, negatifs = terms.count_terms(comptes, seuil)
    tables = {
        "ton": ton_rows(comptes, seuil),
        "termes": [
            {"terme": terme, "commentaires": n, "negatifs": negatifs[terme]}
            for terme, n in sorted(commentaires.items())
        ],
        "entites": sorted(
            entites.count_entities(comptes, seuil, event_id), key=lambda item: item["nom"]
        ),
        "moments": moments_rows(comptes, seuil, event_id),
        "couverture": couverture_rows(comptes, seuil, ecrit_le),
        "etiquettes": [
            {
                "id": row.id,
                "video_id": row.video_id,
                "sentiment": row.sentiment,
                "sentiment_score": row.sentiment_score,
                "theme": row.theme,
            }
            for row in sorted(rows, key=lambda row: row.id)
            if row.sentiment
        ],
    }
    for nom, lignes in tables.items():
        write_table(path / f"{nom}.parquet", lignes, TABLES[nom])


def write_meta(event: Event, videos: list[Video], ecrit_le: str) -> Path:
    """Écrit les métadonnées de l'événement et de ses vidéos."""
    path = event_dir(event.id) / "evenement.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "id": event.id,
        "nom": event.nom,
        "competition": event.competition,
        "date": event.date.isoformat(),
        "suivi": event.suivi,
        "ecrit_le": ecrit_le,
        "videos": [
            {
                "id": video.id,
                "titre": video.titre,
                "chaine": video.chaine,
                "source_type": video.source_type,
                "statut": video.statut,
            }
            for video in videos
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def log_run(entree: dict) -> None:
    """Ajoute une ligne au journal du gold."""
    path = gold_root() / "journal.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as journal:
        journal.write(json.dumps(entree, ensure_ascii=False) + "\n")


def write_gold(session, event_id: str) -> dict:
    """Écrit le gold d'un événement depuis la base, partition par partition.

    Refuse si des commentaires du silver manquent en base : le gold serait écrit
    sur une base incomplète et retirerait des partitions encore valables.
    """
    event = session.get(Event, event_id)
    if not event:
        raise ValueError(f"Événement inconnu : {event_id}")
    videos = list(
        session.scalars(select(Video).where(Video.event_id == event_id).order_by(Video.id))
    )
    rows = []
    if videos:
        rows = list(
            session.scalars(
                select(Comment).where(Comment.video_id.in_([video.id for video in videos]))
            )
        )
    manquants = silver_ids(event_id) - {row.id for row in rows}
    if manquants:
        raise ValueError(
            f"{len(manquants)} commentaires du silver manquent en base : "
            "lancer d'abord la reconstruction (app.pipeline.rebuild)"
        )

    seuil = config.SEUIL_CONFIANCE
    ecrit_le = datetime.now(timezone.utc).isoformat(timespec="seconds")
    par_jour: dict[str, list] = {}
    for row in rows:
        par_jour.setdefault(utc(row.fetched_at).date().isoformat(), []).append(row)

    existantes = partitions(event_id)
    figees = {
        jour: path
        for jour, path in existantes.items()
        if jour not in par_jour and is_frozen(path)
    }
    retirees = []
    for jour, path in existantes.items():
        if jour not in par_jour and jour not in figees:
            shutil.rmtree(path)
            retirees.append(jour)

    marques = watermarks(figees)
    exclus = 0
    for jour, own in sorted(par_jour.items()):
        comptes = [
            row
            for row in own
            if row.video_id not in marques or utc(row.published_at) > marques[row.video_id]
        ]
        exclus += len(own) - len(comptes)
        path = event_dir(event_id) / f"{PREFIXE}{jour}"
        write_partition(path, own, comptes, event_id, seuil, ecrit_le)

    write_meta(event, videos, ecrit_le)
    resultat = {
        "evenement": event_id,
        "ecrit_le": ecrit_le,
        "modele_ton": config.SENTIMENT_MODEL,
        "seuil": seuil,
        "commentaires": len(rows),
        "ecartes_deja_comptes": exclus,
        "partitions_ecrites": sorted(par_jour),
        "partitions_figees": sorted(figees),
        "partitions_retirees": retirees,
    }
    log_run(resultat)
    return resultat


def read_meta(event_id: str) -> dict:
    """Lit les métadonnées gold d'un événement, ou renvoie un dictionnaire vide."""
    path = event_dir(event_id) / "evenement.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_gold(event_id: str) -> dict:
    """Réunit les agrégats de toutes les partitions d'un événement.

    Les termes et les entités sont additionnés d'une partition à l'autre : un
    commentaire n'appartient qu'à un seul jour de collecte.
    """
    ton, couverture, moments = [], [], []
    commentaires: Counter = Counter()
    negatifs: Counter = Counter()
    noms: dict[str, dict] = {}
    parts = partitions(event_id)
    for path in parts.values():
        ton.extend(read_table(path / "ton.parquet"))
        couverture.extend(read_table(path / "couverture.parquet"))
        moments.extend(read_table(path / "moments.parquet"))
        for ligne in read_table(path / "termes.parquet"):
            commentaires[ligne["terme"]] += ligne["commentaires"]
            negatifs[ligne["terme"]] += ligne["negatifs"]
        for ligne in read_table(path / "entites.parquet"):
            cumul = noms.setdefault(
                ligne["nom"],
                {"nom": ligne["nom"], "type": ligne["type"], "commentaires": 0, "negatifs": 0},
            )
            cumul["commentaires"] += ligne["commentaires"]
            cumul["negatifs"] += ligne["negatifs"]
    return {
        "ton": ton,
        "couverture": couverture,
        "termes": (commentaires, negatifs),
        "entites": list(noms.values()),
        "moments": moments,
        "partitions": len(parts),
        "figees": sum(is_frozen(path) for path in parts.values()),
    }


def read_etiquettes(event_id: str) -> dict[str, dict]:
    """Étiquettes par commentaire des partitions encore conservées."""
    etiquettes = {}
    for path in partitions(event_id).values():
        for ligne in read_table(path / "etiquettes.parquet"):
            etiquettes[ligne["id"]] = ligne
    return etiquettes


def main() -> None:
    """Commande dédiée : python -m app.pipeline.gold --evenement <id>."""
    parser = argparse.ArgumentParser(description="Écrit le gold d'un événement.")
    parser.add_argument("--evenement", required=True, help="identifiant de l'événement")
    args = parser.parse_args()
    print(f"base : {database_name()}")
    init_db()
    with Session() as session:
        try:
            print(write_gold(session, args.evenement))
        except ValueError as error:
            raise SystemExit(f"refus : {error}")


if __name__ == "__main__":
    main()
