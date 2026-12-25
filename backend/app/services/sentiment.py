"""Sentiment des commentaires par un modèle XLM-R multilingue, par lots."""

from app.core import config
from app.core.config import LANGUES
from app.db.database import Comment, Session, init_db

MODEL_NAME = config.SENTIMENT_MODEL

LABELS = {
    "label_0": "negatif",
    "negative": "negatif",
    "neg": "negatif",
    "label_1": "neutre",
    "neutral": "neutre",
    "neu": "neutre",
    "label_2": "positif",
    "positive": "positif",
    "pos": "positif",
}

_classifier = None


def normalize_label(raw: str) -> str:
    """Traduit une étiquette du modèle en negatif, neutre ou positif."""
    key = str(raw).strip().lower()
    if key not in LABELS:
        raise ValueError(f"Étiquette de sentiment inconnue : {raw}")
    return LABELS[key]


def classifier():
    """Charge le modèle une seule fois ; le téléchargement a lieu au premier appel."""
    global _classifier
    if _classifier is None:
        from transformers import pipeline

        _classifier = pipeline(
            "sentiment-analysis",
            model=MODEL_NAME,
            tokenizer=MODEL_NAME,
            truncation=True,
            max_length=128,
            batch_size=config.SENTIMENT_BATCH,
        )
    return _classifier


def analyze_batch(texts: list[str]) -> list[dict | None]:
    """Donne le sentiment de chaque texte ; un texte vide donne None."""
    results: list[dict | None] = [None] * len(texts)
    kept = [(index, text) for index, text in enumerate(texts) if text and text.strip()]
    if not kept:
        return results
    outputs = classifier()([text for _, text in kept])
    for (index, _), output in zip(kept, outputs):
        results[index] = {
            "sentiment": normalize_label(output["label"]),
            "score": round(float(output["score"]), 4),
        }
    return results


def scope_query(query, event_id: str | None, video_id: str | None):
    """Restreint une requête de commentaires à un événement ou à une vidéo."""
    if video_id:
        query = query.filter(Comment.video_id == video_id)
    if event_id:
        query = query.join(Comment.video).filter_by(event_id=event_id)
    return query


def clear_out_of_perimeter(
    session, event_id: str | None = None, video_id: str | None = None
) -> int:
    """Vide le ton hors périmètre : autre langue ou commentaire répétitif.

    Le score et le thème partent avec le ton : sans ton, ils ne veulent plus rien dire.
    """
    rows = scope_query(session.query(Comment), event_id, video_id).filter(
        Comment.sentiment.isnot(None)
    )
    cleared = 0
    for row in rows:
        if row.repetitif or row.langue not in LANGUES:
            row.sentiment = None
            row.sentiment_score = None
            row.theme = None
            cleared += 1
    return cleared


def label_comments(
    session,
    event_id: str | None = None,
    video_id: str | None = None,
    recompute: bool = False,
    suivi=None,
) -> dict:
    """Étiquette les commentaires fr, en et ar non répétitifs, par lots.

    Les commentaires hors périmètre perdent leur sentiment : ils restent non analysés.
    Par défaut seuls les commentaires sans sentiment sont traités ; ``recompute``
    recalcule aussi les autres et remplit le score de confiance. ``suivi``, s'il
    est donné, reçoit après chaque lot le nombre de commentaires traités et le total.
    """
    cleared = clear_out_of_perimeter(session, event_id, video_id)
    query = scope_query(session.query(Comment), event_id, video_id).filter(
        Comment.repetitif.is_(False),
        Comment.langue.in_(LANGUES),
    )
    if not recompute:
        query = query.filter(Comment.sentiment.is_(None))
    rows = query.order_by(Comment.published_at).all()
    total = 0
    for start in range(0, len(rows), config.SENTIMENT_BATCH):
        chunk = rows[start : start + config.SENTIMENT_BATCH]
        results = analyze_batch([row.texte for row in chunk])
        for row, result in zip(chunk, results):
            if result:
                row.sentiment = result["sentiment"]
                row.sentiment_score = result["score"]
                total += 1
        if suivi:
            suivi(start + len(chunk), len(rows))
    return {"commentaires_etiquetes": total, "sentiment_vide": cleared}


def main() -> None:
    """Commande dédiée : python -m app.services.sentiment --evenement <id>."""
    import argparse

    parser = argparse.ArgumentParser(description="Étiquette le sentiment des commentaires.")
    parser.add_argument("--evenement", help="identifiant de l'événement")
    parser.add_argument("--video", help="identifiant de la vidéo")
    parser.add_argument(
        "--tout",
        action="store_true",
        help="recalcule aussi les commentaires déjà étiquetés",
    )
    args = parser.parse_args()
    init_db()
    with Session.begin() as session:
        result = label_comments(
            session,
            event_id=args.evenement,
            video_id=args.video,
            recompute=args.tout,
        )
    print(result)


if __name__ == "__main__":
    main()
