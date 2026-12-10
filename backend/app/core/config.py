"""Configuration lue dans l'environnement."""

import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mio.db")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
APP_API_KEY = os.getenv("APP_API_KEY", "")
DATA_DIR = os.getenv("DATA_DIR", "data")
PURGE_DAYS = int(os.getenv("PURGE_DAYS", "30"))
SENTIMENT_MODEL = os.getenv(
    "SENTIMENT_MODEL", "cardiffnlp/twitter-xlm-roberta-base-sentiment"
)
SENTIMENT_BATCH = int(os.getenv("SENTIMENT_BATCH", "16"))
MAX_PAGES = int(os.getenv("MAX_PAGES", "3"))
REPETITION_MIN = int(os.getenv("REPETITION_MIN", "5"))
# Seuil de confiance du modèle : sous cette valeur, le commentaire est incertain.
SEUIL_CONFIANCE = float(os.getenv("SEUIL_CONFIANCE", "0.55"))
# Fuseau d'affichage des heures dans l'interface.
FUSEAU = os.getenv("FUSEAU", "Europe/Paris")
