"""Chat session reuse for the web UI."""

from pathlib import Path

from carrer_agent.api.routers import agent as agent_router
from carrer_agent.persistence import reset_persistence


def test_session_service_is_reused_across_calls(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SAFEMIGRATE_DATABASE_URL", f"sqlite:///{tmp_path / 'sessions.db'}")
    reset_persistence()
    agent_router.reset_session_service()
    first = agent_router._session_service()
    second = agent_router._session_service()
    assert first is second
    assert first.__class__.__name__ in {"DatabaseSessionService", "InMemorySessionService"}
