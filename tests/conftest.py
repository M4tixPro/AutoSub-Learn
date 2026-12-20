"""Fixtures pentru stocare izolată și API-ul local."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import data_dir
from app.main import create_app
from app.services.dictionary import init_database


@pytest.fixture
def data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOSUB_DATA_DIR", str(tmp_path / "autosub-data"))
    data_dir()
    init_database()
    return tmp_path / "autosub-data"


@pytest.fixture
def client(data_home):
    with TestClient(create_app()) as test_client:
        yield test_client
