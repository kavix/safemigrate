"""Chat session reuse for the web UI."""

from carrer_agent.api.routers import agent as agent_router


def test_session_service_is_reused_across_calls() -> None:
    first = agent_router._session_service()
    second = agent_router._session_service()
    assert first is second
