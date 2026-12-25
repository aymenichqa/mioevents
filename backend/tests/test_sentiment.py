"""Tests du sentiment XLM-R, avec un faux modèle pour aller vite."""

from datetime import date, datetime, timezone

from app.db.database import Comment, Event, Session, Video
from app.services import sentiment


class FauxModele:
    """Faux modèle : positif si le texte contient « bien », sinon négatif."""

    def __call__(self, texts):
        """Renvoie une étiquette par texte, au format de transformers."""
        return [
            {
                "label": "LABEL_2" if "bien" in text else "LABEL_0",
                "score": 0.91,
            }
            for text in texts
        ]


def test_normalize_label():
    """Les étiquettes du modèle deviennent negatif, neutre ou positif."""
    assert sentiment.normalize_label("LABEL_0") == "negatif"
    assert sentiment.normalize_label("neutral") == "neutre"
    assert sentiment.normalize_label("Positive") == "positif"


def test_analyze_batch_ignore_les_vides(monkeypatch):
    """Un lot donne un sentiment par texte non vide, None pour un texte vide."""
    monkeypatch.setattr(sentiment, "_classifier", FauxModele())
    results = sentiment.analyze_batch(["Le match est bien", "", "L'arbitre est mauvais"])
    assert results[0]["sentiment"] == "positif"
    assert results[1] is None
    assert results[2]["sentiment"] == "negatif"
    assert results[2]["score"] == 0.91


def test_label_comments_ecrit_en_base(monkeypatch):
    """Le passage par lots remplit le sentiment des seuls commentaires fr, en et ar."""
    monkeypatch.setattr(sentiment, "_classifier", FauxModele())
    with Session.begin() as session:
        session.merge(
            Event(
                id="ev-sentiment",
                nom="Sentiment",
                competition="Test",
                date=date(2026, 12, 6),
            )
        )
        session.merge(
            Video(
                id="vid-sentiment",
                event_id="ev-sentiment",
                titre="Sentiment",
                source_type="autre",
                statut="importee",
            )
        )
        rows = [
            ("sent-0", "Le match est bien", "fr", False, None),
            ("sent-1", "Tout est mauvais", "en", False, None),
            ("sent-2", "Le match est bien", "autre", False, "positif"),
            ("sent-3", "Le match est bien", "fr", True, "positif"),
            ("sent-4", "Le match est bien", "ar", False, None),
        ]
        for index, (comment_id, text, langue, repetitif, label) in enumerate(rows):
            session.merge(
                Comment(
                    id=comment_id,
                    video_id="vid-sentiment",
                    texte=text,
                    published_at=datetime(2026, 12, 6, 10, index, tzinfo=timezone.utc),
                    langue=langue,
                    repetitif=repetitif,
                    sentiment=label,
                    sentiment_score=0.9 if label else None,
                    theme="joueurs" if label else None,
                )
            )
    with Session.begin() as session:
        result = sentiment.label_comments(session, event_id="ev-sentiment")
    assert result == {"commentaires_etiquetes": 3, "sentiment_vide": 2}
    with Session() as session:
        labels = {row.id: row.sentiment for row in session.query(Comment).all()}
        assert labels["sent-0"] == "positif"
        assert labels["sent-1"] == "negatif"
        assert labels["sent-2"] is None
        assert labels["sent-3"] is None
        assert labels["sent-4"] == "positif"
        # Un ton vidé emporte son score et son thème.
        sorti = session.get(Comment, "sent-2")
        assert sorti.sentiment_score is None
        assert sorti.theme is None
