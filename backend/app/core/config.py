import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./mio.db")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
APP_API_KEY = os.getenv("APP_API_KEY", "")
