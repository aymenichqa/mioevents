"""Tests des couches bronze et silver, de la langue et de la purge."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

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


def test_nombres_ne_sont_pas_de_l_arabizi():
    """Un ordinal, une durée ou un numéro de joueur ne fait pas passer le texte en autre."""
    assert detect_language("The 2nd half was really great") == "en"
    assert detect_language("What a game, 90min of pressure") == "en"
    assert detect_language("Le 1er but est magnifique") == "fr"
    assert detect_language("Le 3e but de cr7 est encore plus beau") == "fr"
    assert detect_language("m3a khoya, 7ta lyoum") == "autre"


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



def test_purge_silver_garde_les_lignes_recentes():
    """Dans un même fichier, la purge retire les lignes anciennes et garde les récentes."""
    base = {
        "video_id": "vid-mixte",
        "event_id": "ev-mixte",
        "texte": "texte",
        "published_at": "2026-12-01T10:00:00Z",
        "langue": "fr",
        "origine": "youtube",
    }
    vieux = (date.today() - timedelta(days=40)).isoformat()
    recent = date.today().isoformat()
    path = silver.write_silver(
        "ev-mixte",
        "vid-mixte",
        [{**base, "id": "vieux", "collecte": vieux}, {**base, "id": "recent", "collecte": recent}],
    )
    assert str(path) in purge.purge_silver()
    assert [row["id"] for row in silver.read_rows(path)] == ["recent"]
    # Un second passage ne trouve plus rien à retirer et ne réécrit pas le fichier.
    assert str(path) not in purge.purge_silver()


@pytest.mark.parametrize(
    ("minutes", "debut"),
    [(10, "21:40"), (60, "21:00"), (120, "20:00"), (1440, "00:00")],
)
def test_tranches_de_toutes_tailles(minutes, debut):
    """Une date tombe au début de sa tranche, même pour des tranches de plus d'une heure."""
    from app.services.tableau import floor_moment

    moment = datetime(2026, 12, 8, 21, 45, 30, tzinfo=timezone.utc)
    assert floor_moment(moment, minutes).strftime("%H:%M") == debut


def page_de(*commentaires):
    """Fausse page commentThreads : une liste de (id, texte)."""
    return {
        "items": [
            {
                "snippet": {
                    "topLevelComment": {
                        "id": cle,
                        "snippet": {"textDisplay": texte, "publishedAt": "2026-12-01T10:00:00Z"},
                    }
                }
            }
            for cle, texte in commentaires
        ]
    }


def test_silver_date_de_collecte_du_bronze():
    """Le silver et la base datent chaque commentaire par son fichier bronze, pas par le jour du calcul.

    Un commentaire relu garde sa dernière version et sa dernière date ; un commentaire
    lu une seule fois garde sa date d'origine ; un texte vide est écarté ; une ligne
    qui ne vient plus du bronze disparaît du silver.
    """
    event_id, video_id = "ev-dates", "vid-dates"
    jour_1 = date.today() - timedelta(days=6)
    jour_2 = date.today() - timedelta(days=2)
    bronze.write_bronze(event_id, video_id,
                        [page_de(("a", "Premier avis sur le match"), ("b", "Le match est bon"))], jour_1)
    bronze.write_bronze(event_id, video_id,
                        [page_de(("a", "Avis corrigé sur le match"), ("c", "https://example.com"))], jour_2)
    ancienne = {
        "id": "perime", "video_id": video_id, "event_id": event_id, "texte": "ligne en trop",
        "published_at": "2026-12-01T10:00:00Z", "langue": "fr", "origine": "youtube",
        "collecte": jour_1.isoformat(),
    }
    silver.write_silver(event_id, video_id, [ancienne])
    with Session.begin() as session:
        session.merge(Event(id=event_id, nom="Dates", competition="Test", date=jour_1))
        session.merge(Video(id=video_id, event_id=event_id, titre="", source_type="autre",
                            statut="importee"))
    with Session.begin() as session:
        resultat = run.etape_silver(session, event_id)
        controle = run.etape_bronze(session, event_id)

    assert "2 commentaires, 1 vides écartés" in resultat["lignes"]
    assert "0 doublons" in controle["lignes"]
    lignes = {row["id"]: row for row in silver.read_rows(silver.silver_path(event_id, video_id))}
    assert set(lignes) == {"a", "b"}
    assert lignes["a"]["collecte"] == jour_2.isoformat()
    assert lignes["a"]["texte"] == "Avis corrigé sur le match"
    assert lignes["b"]["collecte"] == jour_1.isoformat()
    with Session() as session:
        assert session.get(Comment, "c") is None
        lu_une_fois = session.get(Comment, "b").fetched_at
        assert lu_une_fois.replace(tzinfo=timezone.utc).date() == jour_1


def test_bronze_mal_nomme_refuse():
    """Un fichier bronze dont le nom n'est pas une date est signalé, pas ignoré."""
    dossier = Path(config.DATA_DIR) / "bronze" / "ev-nom" / "vid-nom"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "copie.jsonl").write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mal nommé"):
        bronze.read_dated_pages("ev-nom", "vid-nom")
