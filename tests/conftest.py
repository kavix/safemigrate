"""Shared pytest configuration. ThunderID stays off unless a test enables it."""

import pytest


@pytest.fixture(autouse=True)
def _disable_thunderid_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THUNDERID_ENABLED", "false")
