"""Configuration lue dans l'environnement."""

import os

# Périmètre fixe de l'analyse : trois langues et trois tons.
LANGUES = ("fr", "en", "ar")
TONS = ("positif", "neutre", "negatif")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mio.db")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
APP_API_KEY = os.getenv("APP_API_KEY", "")
DATA_DIR = os.getenv("DATA_DIR", "data")
# Modèles de ton entraînés sur les annotations, avec leur registre.
MODELS_DIR = os.getenv("MODELS_DIR", "models")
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
# Alerte de pic : plus de ALERTE_PART % de négatif sur au moins ALERTE_MIN commentaires sûrs.
ALERTE_PART = float(os.getenv("ALERTE_PART", "40"))
ALERTE_MIN = int(os.getenv("ALERTE_MIN", "20"))
