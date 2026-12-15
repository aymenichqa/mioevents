"""Tests de la commande qui supprime un événement vide."""

from datetime import date, datetime, timezone

import pytest

from app.db.database import Comment, Event, Session, Video
from app.pipeline import supprimer_evenement


def creer(event_id: str, avec_video: bool = False, avec_commentaire: bool = False) -> None:
    """Crée un événement de test, avec ou sans contenu."""
    with Session.begin() as session:
        session.merge(
            Event(
                id=event_id,
                nom="Suppression",
                competition="Test",
                date=date(2026, 12, 8),
            )
        )
        if avec_video:
            session.merge(
                Video(
                    id=f"vid-{event_id}",
                    event_id=event_id,
                    titre="Vidéo",
                    source_type="autre",
                    statut="importee",
                )
            )
        if avec_commentaire:
            session.merge(
                Comment(
                    id=f"com-{event_id}",
                    video_id=f"vid-{event_id}",
                    texte="Le match est bon",
                    published_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
                )
            )


def test_supprime_un_evenement_vide():
    """Un événement sans vidéo ni commentaire est retiré de la base."""
    creer("sup-vide")
    with Session.begin() as session:
        result = supprimer_evenement.supprimer(session, "sup-vide")
    assert result["videos"] == 0
    assert result["commentaires"] == 0
    with Session() as session:
        assert session.get(Event, "sup-vide") is None


def test_refuse_un_evenement_avec_video():
    """Un événement qui a une vidéo est refusé, et reste en base."""
    creer("sup-video", avec_video=True)
    with Session.begin() as session:
        with pytest.raises(SystemExit):
            supprimer_evenement.supprimer(session, "sup-video")
    with Session() as session:
        assert session.get(Event, "sup-video") is not None
        assert session.get(Video, "vid-sup-video") is not None


def test_refuse_un_evenement_avec_commentaire():
    """Un événement qui a un commentaire est refusé, et garde ses lignes."""
    creer("sup-commentaire", avec_video=True, avec_commentaire=True)
    with Session.begin() as session:
        with pytest.raises(SystemExit):
            supprimer_evenement.supprimer(session, "sup-commentaire")
    with Session() as session:
        assert session.get(Event, "sup-commentaire") is not None
        assert session.get(Comment, "com-sup-commentaire") is not None


def test_refuse_un_evenement_inconnu():
    """Un identifiant inconnu est refusé et n'écrit rien."""
    with Session.begin() as session:
        with pytest.raises(SystemExit):
            supprimer_evenement.supprimer(session, "sup-inconnu")
