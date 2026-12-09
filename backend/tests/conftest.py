"""Prépare la base et le dossier de données des tests."""

import os
import shutil
import tempfile

TMP = tempfile.mkdtemp(prefix="mio-tests-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{TMP}/test.db")
os.environ["DATA_DIR"] = f"{TMP}/data"
os.environ["APP_API_KEY"] = "test-cle"
os.environ["YOUTUBE_API_KEY"] = ""

from app.db.database import Base, engine

Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)


def pytest_sessionfinish(session, exitstatus):
    """Supprime le dossier temporaire à la fin des tests."""
    shutil.rmtree(TMP, ignore_errors=True)
