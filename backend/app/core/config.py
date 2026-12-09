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
