"""A2A (Agent-to-Agent) ASGI servers for SafeMigrate services."""

import os
from functools import lru_cache
from typing import Any

from google.adk.a2a.utils.agent_to_a2a import to_a2a

from carrer_agent.agents.coordinator import build_coordinator_agent
from carrer_agent.agents.specialists import create_agency_vacancy_agent, create_flight_ticket_agent
from carrer_agent.persistence import configure_persistence
from carrer_agent.tools.rag import try_enable_pgvector


def _resolve_a2a_endpoint(default_port: int) -> tuple[str, int, str]:
    """Return (host, port, protocol) for the advertised A2A AgentCard URL."""
    public_host = (
        os.getenv("SAFEMIGRATE_A2A_PUBLIC_HOST")
        or os.getenv("RAILWAY_PUBLIC_DOMAIN")
        or ""
    ).strip()
    if public_host:
        protocol = os.getenv("SAFEMIGRATE_A2A_PUBLIC_PROTOCOL", "https").strip() or "https"
        port = int(os.getenv("SAFEMIGRATE_A2A_PUBLIC_PORT", "443" if protocol == "https" else "80"))
        return public_host, port, protocol

    return "0.0.0.0", int(os.getenv("PORT", str(default_port))), "http"


def _oauth_security_schemes() -> dict[str, Any] | None:
    """Advertise ThunderID bearer auth on AgentCards when identity is enabled."""
    from carrer_agent.identity.thunderid import thunderid_base_url, thunderid_enabled

    if not thunderid_enabled():
        return None
    try:
        from a2a.types import SecurityScheme
    except ImportError:
        return None
    issuer = thunderid_base_url()
    try:
        scheme = SecurityScheme(
            type="oauth2",
            description="ThunderID agent access token",
        )
    except Exception:
        scheme = {"type": "oauth2", "description": f"ThunderID bearer token from {issuer}"}
    return {"thunderid": scheme}


@lru_cache(maxsize=1)
def create_agency_a2a_app() -> Any:
    """Lazily build the standalone A2A server for SLBFE agency & fee checks."""
    configure_persistence()
    try_enable_pgvector()
    host, port, proto = _resolve_a2a_endpoint(8001)
    app = to_a2a(
        create_agency_vacancy_agent(),
        host=host,
        port=port,
        protocol=proto,
        security_schemes=_oauth_security_schemes(),
        default_skill_security=[{"thunderid": ["agency:verify"]}] if _oauth_security_schemes() else None,
    )
    from carrer_agent.api.security import wrap_a2a_with_thunderid

    return wrap_a2a_with_thunderid(
        app,
        audience=os.getenv("THUNDERID_AGENCY_AUDIENCE", "http://localhost:8001"),
        required_scopes=["agency:verify"],
    )


@lru_cache(maxsize=1)
def create_flight_a2a_app() -> Any:
    """Lazily build the standalone A2A server for flight-ticket verification."""
    configure_persistence()
    try_enable_pgvector()
    host, port, proto = _resolve_a2a_endpoint(8003)
    app = to_a2a(
        create_flight_ticket_agent(),
        host=host,
        port=port,
        protocol=proto,
        security_schemes=_oauth_security_schemes(),
        default_skill_security=[{"thunderid": ["flights:verify"]}] if _oauth_security_schemes() else None,
    )
    from carrer_agent.api.security import wrap_a2a_with_thunderid

    return wrap_a2a_with_thunderid(
        app,
        audience=os.getenv("THUNDERID_FLIGHT_AUDIENCE", "http://localhost:8003"),
        required_scopes=["flights:verify"],
    )


@lru_cache(maxsize=1)
def create_safemigrate_a2a_app() -> Any:
    """Lazily build the full SafeMigrate coordinator A2A server."""
    configure_persistence()
    try_enable_pgvector()
    host, port, proto = _resolve_a2a_endpoint(8002)
    app = to_a2a(
        build_coordinator_agent(),
        host=host,
        port=port,
        protocol=proto,
        security_schemes=_oauth_security_schemes(),
        default_skill_security=[{"thunderid": ["agent:access"]}] if _oauth_security_schemes() else None,
    )
    from carrer_agent.api.security import wrap_a2a_with_thunderid

    return wrap_a2a_with_thunderid(
        app,
        audience=os.getenv("THUNDERID_COORDINATOR_AUDIENCE", "http://localhost:8002"),
        required_scopes=["agent:access"],
    )


def __getattr__(name: str) -> Any:
    """Provide lazy module-level aliases for ASGI servers (e.g. uvicorn)."""
    if name == "agency_a2a_app":
        return create_agency_a2a_app()
    if name == "flight_a2a_app":
        return create_flight_a2a_app()
    if name == "safemigrate_a2a_app":
        return create_safemigrate_a2a_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
