from __future__ import annotations

import copy
import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from jobs_model_server.app import create_app
from jobs_model_server.config import DEV_MOCK, load_settings


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """避免開發者環境中的 JOBS_MS_* 影響測試。"""
    for k in list(os.environ):
        if k.upper().startswith("JOBS_MS_"):
            monkeypatch.delenv(k, raising=False)


def make_client(data: dict[str, Any] | None = None) -> TestClient:
    settings = load_settings(data=copy.deepcopy(data if data is not None else DEV_MOCK))
    return TestClient(create_app(settings))


@pytest.fixture
def client() -> Iterator[TestClient]:
    with make_client() as c:
        yield c
