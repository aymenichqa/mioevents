"""Tables de la base : événements, vidéos et commentaires."""

from datetime import date, datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from app.core.config import DATABASE_URL

engine = create_engine(DATABASE_URL)
Session = sessionmaker(engine)


class Base(DeclarativeBase):
    """Base commune de toutes les tables."""


def init_db() -> None:
    """Crée les tables si elles n'existent pas encore, puis met à jour leur forme."""
    Base.metadata.create_all(engine)
    # La colonne event.suivi n'a jamais servi : elle est retirée des bases anciennes.
    if "suivi" in {colonne["name"] for colonne in inspect(engine).get_columns("event")}:
        with engine.begin() as connexion:
            connexion.execute(text("ALTER TABLE event DROP COLUMN suivi"))


def database_name(url: str | None = None) -> str:
    """Renvoie le nom de la base lu dans l'URL, sans utilisateur ni mot de passe."""
    path = urlparse(url or DATABASE_URL).path
    return path.rstrip("/").rsplit("/", 1)[-1] or "inconnue"


def is_test_database(url: str) -> bool:
    """Vrai si l'URL vise une base de test, c'est-à-dire un nom qui contient test."""
    return "test" in database_name(url).lower()


class Event(Base):
    """Un match qui regroupe plusieurs vidéos YouTube."""

    __tablename__ = "event"

    id: Mapped[str] = mapped_column(primary_key=True)
    nom: Mapped[str]
    competition: Mapped[str]
    date: Mapped[date] = mapped_column(Date)
    videos: Mapped[list["Video"]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )


class Video(Base):
    """Une source YouTube rattachée à un événement."""

    __tablename__ = "video"

    id: Mapped[str] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("event.id"), index=True)
    titre: Mapped[str] = mapped_column(default="")
    chaine: Mapped[str] = mapped_column(default="", server_default="")
    source_type: Mapped[str] = mapped_column(default="autre")
    statut: Mapped[str] = mapped_column(default="nouveau")
    event: Mapped[Event] = relationship(back_populates="videos")
    comments: Mapped[list["Comment"]] = relationship(
        back_populates="video", cascade="all, delete-orphan"
    )


class Comment(Base):
    """Un commentaire stocké sans aucune identité d'auteur."""

    __tablename__ = "comment"

    id: Mapped[str] = mapped_column(primary_key=True)
    video_id: Mapped[str] = mapped_column(
        ForeignKey("video.id", ondelete="CASCADE"), index=True
    )
    texte: Mapped[str]
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    langue: Mapped[str | None] = mapped_column(default=None)
    repetitif: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    sentiment: Mapped[str | None] = mapped_column(default=None)
    sentiment_score: Mapped[float | None] = mapped_column(default=None)
    theme: Mapped[str | None] = mapped_column(default=None)
    origine: Mapped[str] = mapped_column(default="youtube")
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    video: Mapped[Video] = relationship(back_populates="comments")


class Annotation(Base):
    """Le ton donné à la main par un annotateur, pour entraîner le modèle.

    Aucun texte n'est copié ici : le texte reste dans ``comment``. La purge des
    30 jours retire l'annotation avec son commentaire.
    """

    __tablename__ = "annotation"

    comment_id: Mapped[str] = mapped_column(primary_key=True)
    annotateur: Mapped[str] = mapped_column(primary_key=True)
    ton: Mapped[str]
    ironie: Mapped[bool] = mapped_column(Boolean, default=False)
    doute: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_le: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
