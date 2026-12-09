"""Prépare la base et le dossier de données des tests."""

import os
import shutil
import tempfile

import pytest

TMP = tempfile.mkdtemp(prefix="mio-tests-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{TMP}/test.db")
os.environ["DATA_DIR"] = f"{TMP}/data"
os.environ["APP_API_KEY"] = "test-cle"
os.environ["YOUTUBE_API_KEY"] = ""

from app.db.database import Base, engine, is_test_database

# Les tests vident les tables : on refuse une base dont le nom ne dit pas « test ».
if not is_test_database(os.environ["DATABASE_URL"]):
    raise pytest.UsageError(
        "DATABASE_URL ne vise pas une base de test (nom sans « test »). "
        "Les tests vident les tables : choisir une base dédiée, par exemple mio_test."
    )

Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)


def pytest_sessionfinish(session, exitstatus):
    """Supprime le dossier temporaire à la fin des tests."""
    shutil.rmtree(TMP, ignore_errors=True)
