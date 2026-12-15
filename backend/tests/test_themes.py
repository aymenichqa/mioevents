"""Tests du classement par thème, avec un faux modèle de vecteurs."""

from datetime import date, datetime, timezone

from app.db.database import Comment, Event, Session, Video
from app.services import themes

MOTS = (
    (0, ("arbitr", "referee", "حكم")),
    (1, ("entra", "coach", "manager")),
    (2, ("joueur", "player")),
    (3, ("tactique", "tactic")),
    (4, ("diffus", "stream", "broadcast")),
)


class FauxEncodeur:
    """Faux modèle : un vecteur d'une seule case, choisie par un mot du texte."""

    def encode(self, texts, normalize_embeddings=True, batch_size=32):
        """Renvoie un vecteur par texte, centré sur le thème reconnu."""
        vectors = []
        for texte in texts:
            cible = texte.casefold()
            vector = [0.0] * 6
            for dimension, mots in MOTS:
                if any(mot in cible for mot in mots):
                    vector[dimension] = 1.0
                    break
            vectors.append(vector)
        return vectors


def test_configuration_des_themes():
    """Le fichier donne six clés attendues, un seuil et une description par langue."""
    data = themes.load_config()
    assert list(data["themes"]) == [
        "arbitrage",
        "entraineur",
        "joueurs",
        "tactique",
        "diffusion",
    ]
    assert 0 < data["seuil"] < 1
    cles, textes = themes.descriptions(data)
    assert len(cles) == 5 and len(textes) == 15
    assert data["langues"] == ["fr", "en", "ar"]
    assert all("ar" in data["themes"][cle] for cle in cles)
    assert data["licence"] == "Apache-2.0"


def test_choix_du_theme_et_seuil():
    """Le thème le plus proche gagne ; sous le seuil, le commentaire passe en autre."""
    assert themes.choose([0.2, 0.7, 0.1], 0.35) == 1
    assert themes.choose([0.2, 0.3, 0.1], 0.35) is None
    assert themes.choose([], 0.35) is None
    assert themes.best_by_theme([0.1, 0.8, 0.9, 0.2], ["a", "b"]) == [0.8, 0.9]


def test_assign_ecrit_le_theme(monkeypatch):
    """Le classement remplit le thème des seuls commentaires analysés et non répétitifs."""
    monkeypatch.setattr(themes, "model", lambda: FauxEncodeur())
    with Session.begin() as session:
        session.merge(
            Event(
                id="ev-themes",
                nom="Thèmes",
                competition="Test",
                date=date(2026, 12, 8),
            )
        )
        session.merge(
            Video(
                id="vid-themes",
                event_id="ev-themes",
                titre="Thèmes",
                source_type="autre",
                statut="importee",
            )
        )
        rows = [
            ("th-0", "L'arbitre siffle mal", "fr", False, "negatif"),
            ("th-1", "Le coach doit partir", "fr", False, "negatif"),
            ("th-2", "Yamal est un joueur immense", "en", False, "positif"),
            ("th-3", "bonne tactique ce soir", "fr", False, "neutre"),
            ("th-4", "le stream coupait", "fr", False, "neutre"),
            ("th-5", "belle journée", "fr", False, "neutre"),
            ("th-6", "l'arbitre est nul", "fr", True, "negatif"),
            ("th-7", "l'arbitre est nul", "autre", False, None),
            ("th-8", "الحكم ظلمنا اليوم", "ar", False, "negatif"),
        ]
        for index, (comment_id, texte, langue, repetitif, sentiment) in enumerate(rows):
            session.merge(
                Comment(
                    id=comment_id,
                    video_id="vid-themes",
                    texte=texte,
                    published_at=datetime(2026, 12, 9, 10, index, tzinfo=timezone.utc),
                    langue=langue,
                    repetitif=repetitif,
                    sentiment=sentiment,
                    sentiment_score=0.9,
                )
            )
    with Session.begin() as session:
        result = themes.assign(session, event_id="ev-themes")
    assert result["commentaires_themes"] == 7
    with Session() as session:
        trouves = {row.id: row.theme for row in session.query(Comment).all() if row.id.startswith("th-")}
    assert trouves["th-0"] == "arbitrage"
    assert trouves["th-1"] == "entraineur"
    assert trouves["th-2"] == "joueurs"
    assert trouves["th-3"] == "tactique"
    assert trouves["th-4"] == "diffusion"
    assert trouves["th-5"] == "autre"
    assert trouves["th-6"] is None
    assert trouves["th-7"] is None
    assert trouves["th-8"] == "arbitrage"


def test_resume_avec_part_d_autre():
    """Le résumé compte les thèmes sûrs, la part d'autre et dix exemples au plus."""
    from types import SimpleNamespace as Row

    rows = [
        Row(texte=f"arbitre {index}", sentiment="negatif", sentiment_score=0.9,
            langue="fr", repetitif=False, theme="arbitrage", id=f"r{index}")
        for index in range(6)
    ] + [
        Row(texte=f"rien {index}", sentiment="neutre", sentiment_score=0.9,
            langue="fr", repetitif=False, theme="autre", id=f"a{index}")
        for index in range(4)
    ]
    result = themes.summary(rows, 0.55)
    par_cle = {item["cle"]: item for item in result["themes"]}
    assert par_cle["arbitrage"]["commentaires"] == 6
    assert par_cle["arbitrage"]["negatif"] == 6
    assert result["part_autre"] == 40.0
    assert len(result["exemples_autre"]) == 4
    assert result["sans_theme"] == 0
    assert result["calcule"] is True
