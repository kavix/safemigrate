"""Shared pytest configuration. ThunderID stays off unless a test enables it."""

import os

import pytest


@pytest.fixture(autouse=True)
def _disable_thunderid_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THUNDERID_ENABLED", "false")


@pytest.fixture(autouse=True, scope="session")
def _ml_model_dir(tmp_path_factory: pytest.TempPathFactory) -> None:
    os.environ["SAFEMIGRATE_MODEL_DIR"] = str(tmp_path_factory.mktemp("models"))
