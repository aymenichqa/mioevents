"""Configuration lue dans l'environnement."""

import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mio.db")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
APP_API_KEY = os.getenv("APP_API_KEY", "")
DATA_DIR = os.getenv("DATA_DIR", "data")
PURGE_DAYS = int(os.getenv("PURGE_DAYS", "30"))
MAX_PAGES = int(os.getenv("MAX_PAGES", "3"))
