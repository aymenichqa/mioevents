"""Générateur de commentaires synthétiques, réservé aux tests automatiques.

Ces commentaires ne vont jamais dans la démo : elle ne montre que de vrais commentaires.
"""

from datetime import date, datetime, timedelta, timezone

from app.db.database import Comment, Event, Session, Video, init_db
from app.pipeline import bronze, silver

EVENT_ID = "ligue-1-2026-12-05-psg-om"
VIDEOS = (
    ("demoVID0001", "Résumé PSG - OM", "resume"),
    ("demoVID0002", "Réactions des supporters", "reactions"),
)
FR_TEXTS = (
    "L'arbitrage est catastrophique ce soir, ce penalty n'existe pas.",
    "Le coach aurait dû changer de tactique après la pause.",
    "Quel match incroyable, les joueurs ont tout donné !",
    "La diffusion coupe sans arrêt, c'est pénible.",
    "L'arbitre avantage clairement l'équipe adverse.",
    "Le gardien a fait des arrêts magnifiques 😍",
    "Cette défense est trop lente, on va encaisser encore.",
    "Super ambiance au stade, bravo aux supporters 👏",
    "Le commentateur est insupportable, il crie tout le temps.",
    "Le milieu de terrain a été excellent, belle tactique.",
    "Je suis déçu du résultat mais l'équipe a progressé.",
    "Le penalty était justifié, arrêtez de vous plaindre.",
)
EN_TEXTS = (
    "The referee was terrible tonight, that was never a penalty.",
    "Great game, both teams played with heart.",
    "The stream keeps freezing, very annoying.",
    "The coach made the wrong substitutions again.",
    "Amazing save by the keeper 😮",
    "Our defence is too slow, we will concede again.",
    "Best atmosphere I have seen this season.",
    "The commentator talks too much, please stop.",
    "The midfield was excellent today.",
    "I am happy with the result, well deserved.",
    "The referee gave them everything, it is unfair.",
    "This tactic does not work against a high press.",
)


def build_comments(video_id: str, count: int) -> list[dict]:
    """Crée des commentaires français et anglais, avec des heures étalées."""
    now = datetime.now(timezone.utc)
    comments = []
    for index in range(count):
        texts = FR_TEXTS if index % 2 == 0 else EN_TEXTS
        comments.append(
            {
                "id": f"synth-{video_id}-{index:03d}",
                "video_id": video_id,
                "texte": texts[index % len(texts)],
                "published_at": (now - timedelta(minutes=count - index)).isoformat(),
            }
        )
    return comments


def page_for(video_id: str, comments: list[dict]) -> dict:
    """Construit une fausse réponse de l'API, au même format que YouTube."""
    return {
        "videoId": video_id,
        "items": [
            {
                "snippet": {
                    "topLevelComment": {
                        "id": comment["id"],
                        "snippet": {
                            "textDisplay": comment["texte"],
                            "publishedAt": comment["published_at"],
                        },
                    }
                }
            }
            for comment in comments
        ],
    }


def generate(per_video: int = 40) -> dict:
    """Crée un événement de démo, deux vidéos et leurs commentaires synthétiques."""
    with Session.begin() as session:
        if session.get(Event, EVENT_ID):
            return {"statut": "deja-present", "evenement": EVENT_ID}
        session.add(
            Event(
                id=EVENT_ID,
                nom="PSG - OM",
                competition="Ligue 1",
                date=date(2026, 12, 5),
                suivi=True,
            )
        )
        total = 0
        for video_id, titre, source_type in VIDEOS:
            session.add(
                Video(
                    id=video_id,
                    event_id=EVENT_ID,
                    titre=titre,
                    source_type=source_type,
                    statut="importee",
                )
            )
            comments = build_comments(video_id, per_video)
            bronze.write_bronze(EVENT_ID, video_id, [page_for(video_id, comments)])
            rows = silver.rows_from_comments(
                comments, EVENT_ID, video_id, origine="synthetique"
            )
            silver.write_silver(EVENT_ID, video_id, rows)
            for row in rows:
                session.merge(
                    Comment(
                        id=row["id"],
                        video_id=video_id,
                        texte=row["texte"],
                        published_at=datetime.fromisoformat(row["published_at"]),
                        langue=row["langue"],
                        origine="synthetique",
                    )
                )
            total += len(comments)
        return {"statut": "cree", "evenement": EVENT_ID, "commentaires": total}


def main() -> None:
    """Commande dédiée : python -m app.pipeline.synthetic."""
    init_db()
    print(generate())


if __name__ == "__main__":
    main()
