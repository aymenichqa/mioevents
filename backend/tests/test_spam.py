"""Tests du repérage des commentaires répétitifs."""

from datetime import date, datetime, timezone

from app.db.database import Comment, Event, Session, Video

MOMENT = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)


def test_normalize_ignore_casse_et_ponctuation():
    """Deux écritures du même texte donnent la même forme normalisée."""
    from app.services.spam import normalize

    assert normalize("  Tasse ! ") == "tasse"
    assert normalize("TASSE.") == "tasse"


def test_mark_repetitive_par_video():
    """Un texte normalisé vu 5 fois est répétitif, 4 fois ne l'est pas."""
    with Session.begin() as session:
        session.merge(
            Event(id="ev-spam", nom="Spam", competition="Test", date=date(2026, 12, 6))
        )
        for video_id in ("vid-spam-a", "vid-spam-b"):
            session.merge(
                Video(
                    id=video_id,
                    event_id="ev-spam",
                    titre="Spam",
                    source_type="autre",
                    statut="importee",
                )
            )
        for index in range(5):
            session.merge(
                Comment(
                    id=f"spam-a-{index}",
                    video_id="vid-spam-a",
                    texte="Tasse !" if index % 2 else "tasse",
                    published_at=MOMENT,
                )
            )
        for index in range(4):
            session.merge(
                Comment(
                    id=f"spam-b-{index}",
                    video_id="vid-spam-a",
                    texte="Tasse",
                    published_at=MOMENT,
                )
            )
        for index in range(5):
            session.merge(
                Comment(
                    id=f"spam-c-{index}",
                    video_id="vid-spam-b",
                    texte="Tasse",
                    published_at=MOMENT,
                )
            )
        for index in range(3):
            session.merge(
                Comment(
                    id=f"spam-d-{index}",
                    video_id="vid-spam-a",
                    texte="🔥",
                    published_at=MOMENT,
                )
            )

    from app.services.spam import mark_repetitive

    with Session.begin() as session:
        result = mark_repetitive(session, video_id="vid-spam-a")
    assert result["commentaires"] == 12
    assert result["repetitifs"] == 9
    with Session() as session:
        emojis = [session.get(Comment, f"spam-d-{index}") for index in range(3)]
        assert not any(row.repetitif for row in emojis)
        assert session.get(Comment, "spam-c-0").repetitif is False
