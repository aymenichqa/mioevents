"""Tests de la protection de la purge sur une base réelle."""

import sys

import pytest

from app.core import config
from app.pipeline import purge


def test_purge_refuse_base_reelle(monkeypatch):
    """La purge refuse une base dont le nom ne contient pas test, sans option."""
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql+psycopg://mio:pw@127.0.0.1:5432/mio")
    monkeypatch.setattr(sys, "argv", ["purge"])
    with pytest.raises(SystemExit) as error:
        purge.main()
    assert "refus" in str(error.value)
