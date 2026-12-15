"""Tests des couches bronze et silver, de la langue et de la purge."""

from datetime import date, datetime, timedelta, timezone

import pytest

from app.core import config
from app.db.database import Comment, Event, Session, Video, is_test_database
from app.pipeline import bronze, purge, run, silver
from app.services.language import detect_language
from app.services.text import clean_text


def test_garde_base_de_test():
    """La garde accepte seulement un nom de base qui contient « test »."""
    assert is_test_database("sqlite:////tmp/mio-tests/test.db")
    assert is_test_database("postgresql+psycopg://mio:pw@127.0.0.1:5432/mio_test")
    assert not is_test_database("postgresql+psycopg://mio:pw@127.0.0.1:5432/mio")
    assert not is_test_database("sqlite:///./mio.db")


def test_langue_et_nettoyage():
    """La langue est fr, en ou autre ; le nettoyage garde les emojis."""
    assert detect_language("Le match est bon et l'équipe joue bien") == "fr"
    assert detect_language("The referee was very bad for our team") == "en"
    assert detect_language("🔥🔥") == "autre"
    assert clean_text("Salut https://example.com  les   amis 😀") == "Salut les amis 😀"


def test_langue_regle_complete():
    """L'écriture arabe donne ar ; l'arabizi reste autre ; les accents comptent pour le français."""
    assert detect_language("السلام عليكم يا جماعة") == "ar"
    assert detect_language("الحكم ظلمنا اليوم") == "ar"
    assert detect_language("3la slamtek khoya, b7al walo") == "autre"
    assert detect_language("gg") == "autre"
    assert detect_language("C'est un match de fou, l'équipe est très bonne") == "fr"
    assert detect_language("Une équipe géniale, vraiment") == "fr"
    assert detect_language("Great game, the team played well") == "en"


def test_bronze_sans_auteur():
    """Le fichier bronze ne contient aucun nom d'auteur."""
    page = {"items": [{"snippet": {"authorDisplayName": "Nom Interdit"}}]}
    path = bronze.write_bronze("ev-bronze", "vid-bronze", [page], date(2026, 12, 1))
    text = path.read_text(encoding="utf-8")
    assert "Nom Interdit" not in text
    assert "authorDisplayName" not in text


def test_silver_dedoublonne():
    """Deux passages avec le même identifiant donnent une seule ligne silver."""
    comments = [{"id": "x1", "texte": "Le match est bon", "published_at": "2026-12-01T10:00:00Z"}]
    rows = silver.rows_from_comments(comments, "ev-silver", "vid-silver")
    path = silver.write_silver("ev-silver", "vid-silver", rows)
    silver.write_silver("ev-silver", "vid-silver", rows)
    assert len(silver.read_rows(path)) == 1


def test_etapes_du_pipeline():
    """Les étapes se lisent dans l'ordre du pipeline, et une étape inconnue est refusée."""
    assert run.choisir_etapes(None) == list(run.ETAPES)
    assert run.choisir_etapes("ton,import") == ["import", "ton"]
    with pytest.raises(ValueError):
        run.choisir_etapes("inconnue")


def test_incertitude_compte_les_scores_sous_le_seuil():
    """L'étape incertitude sépare les scores sûrs des scores sous le seuil."""
    with Session.begin() as session:
        session.merge(
            Event(id="ev-run", nom="Run", competition="Run", date=date(2026, 12, 1))
        )
        session.merge(
            Video(id="vid-run", event_id="ev-run", titre="Run", source_type="autre")
        )
    with Session.begin() as session:
        for identifiant, score, langue in (
            ("run-sur", 0.9, "fr"),
            ("run-incertain", 0.4, "fr"),
            ("run-autre", 0.9, "autre"),
        ):
            session.merge(
                Comment(
                    id=identifiant,
                    video_id="vid-run",
                    texte="Le match est bon",
                    published_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                    langue=langue,
                    sentiment="positif",
                    sentiment_score=score,
                )
            )
    with Session.begin() as session:
        result = run.etape_incertitude(session, "ev-run")
    assert "2 analysés" in result["lignes"]
    assert "1 sûrs" in result["lignes"]
    assert "1 incertains" in result["lignes"]


def test_purge_base_et_fichiers():
    """La purge retire les textes de plus de 30 jours dans la base et les fichiers."""
    old_day = date.today() - timedelta(days=40)
    fresh_day = date.today()

    page = {"items": []}
    old_bronze = bronze.write_bronze("ev-purge", "vid-purge", [page], old_day)
    fresh_bronze = bronze.write_bronze("ev-purge", "vid-purge", [page], fresh_day)
    row = {
        "id": "purge-1",
        "video_id": "vid-purge",
        "event_id": "ev-purge",
        "texte": "vieux texte",
        "published_at": "2026-01-01T10:00:00Z",
        "langue": "fr",
        "origine": "youtube",
        "collecte": old_day.isoformat(),
    }
    silver.write_silver("ev-purge", "vid-purge", [row])

    with Session.begin() as session:
        session.merge(
            Event(
                id="ev-purge",
                nom="Purge",
                competition="Purge",
                date=date(2026, 12, 1),
            )
        )
        session.merge(
            Video(
                id="vid-purge",
                event_id="ev-purge",
                titre="Purge",
                source_type="autre",
                statut="importee",
            )
        )
    with Session.begin() as session:
        session.merge(
            Comment(
                id="purge-1",
                video_id="vid-purge",
                texte="vieux texte",
                published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                fetched_at=datetime.now(timezone.utc) - timedelta(days=40),
            )
        )
    with Session.begin() as session:
        result = purge.purge_all(session)

    assert result["commentaires"] >= 1
    assert not old_bronze.exists()
    assert fresh_bronze.exists()
    with Session() as session:
        assert session.get(Comment, "purge-1") is None
    assert not silver.silver_path("ev-purge", "vid-purge").exists()

