"""A2A (Agent-to-Agent) ASGI servers for SafeMigrate services."""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from types import SimpleNamespace
from typing import Any, AsyncIterator, Optional
from urllib.parse import urlparse

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from carrer_agent.agents.coordinator import build_coordinator_agent
from carrer_agent.agents.specialists import create_agency_vacancy_agent, create_flight_ticket_agent
from carrer_agent.persistence import configure_persistence
from carrer_agent.tools.rag import try_enable_pgvector

AGENCY_A2A_MOUNT = "/a2a/agency"
FLIGHT_A2A_MOUNT = "/a2a/flight"


def public_api_origin() -> Optional[str]:
    """Return the public HTTPS origin for this API process, if deployed."""
    explicit = os.getenv("SAFEMIGRATE_PUBLIC_API_URL", "").strip().rstrip("/")
    if explicit:
        return explicit
    public_host = (
        os.getenv("SAFEMIGRATE_A2A_PUBLIC_HOST")
        or os.getenv("RAILWAY_PUBLIC_DOMAIN")
        or ""
    ).strip()
    if not public_host:
        return None
    if public_host.startswith("http://") or public_host.startswith("https://"):
        return public_host.rstrip("/")
    protocol = os.getenv("SAFEMIGRATE_A2A_PUBLIC_PROTOCOL", "https").strip() or "https"
    return f"{protocol}://{public_host}".rstrip("/")


def local_api_origin() -> str:
    """Return the local API origin used when no public domain is configured."""
    return os.getenv("THUNDERID_API_AUDIENCE", "http://localhost:8000").rstrip("/")


def mounted_a2a_url(path: str = "") -> str:
    """Return the public URL for an A2A app mounted on the API process."""
    origin = public_api_origin() or local_api_origin()
    suffix = path.rstrip("/")
    return f"{origin}{suffix}" if suffix else origin


def _is_loopback_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "0.0.0.0"}


def reported_a2a_url(role: str, configured: str, standalone_default: str) -> str:
    """Prefer an explicit URL, otherwise the API-mounted public A2A URL."""
    configured = configured.rstrip("/")
    if configured and not (public_api_origin() and _is_loopback_url(configured)):
        return configured
    if public_api_origin() or os.getenv("SAFEMIGRATE_MOUNT_SPECIALIST_A2A", "true").strip().lower() not in (
        "0",
        "false",
        "no",
    ):
        if role == "coordinator":
            return mounted_a2a_url()
        if role == "agency":
            return mounted_a2a_url(AGENCY_A2A_MOUNT)
        if role == "flight":
            return mounted_a2a_url(FLIGHT_A2A_MOUNT)
    return standalone_default.rstrip("/")


def _resolve_a2a_endpoint(default_port: int) -> tuple[str, int, str]:
    """Return (host, port, protocol) for the advertised A2A AgentCard URL."""
    public_host = (
        os.getenv("SAFEMIGRATE_A2A_PUBLIC_HOST")
        or os.getenv("RAILWAY_PUBLIC_DOMAIN")
        or ""
    ).strip()
    if public_host:
        if public_host.startswith("http://") or public_host.startswith("https://"):
            parsed = urlparse(public_host)
            protocol = parsed.scheme or "https"
            host = parsed.hostname or public_host
            port = parsed.port or (443 if protocol == "https" else 80)
            return host, port, protocol
        protocol = os.getenv("SAFEMIGRATE_A2A_PUBLIC_PROTOCOL", "https").strip() or "https"
        port = int(os.getenv("SAFEMIGRATE_A2A_PUBLIC_PORT", "443" if protocol == "https" else "80"))
        return public_host, port, protocol

    return "0.0.0.0", int(os.getenv("PORT", str(default_port))), "http"


def _attach_health(app: Any, service: str) -> Any:
    """Expose /health so Railway and container probes can check A2A processes."""

    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "service": service})

    app.add_route("/health", health, methods=["GET"])
    return app


class _AdvertiseCardUrlMiddleware(BaseHTTPMiddleware):
    """Rewrite AgentCard URLs so mounted A2A apps advertise their public path."""

    def __init__(self, app: Any, public_url: str) -> None:
        super().__init__(app)
        self.public_url = public_url.rstrip("/")

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        if not request.url.path.endswith("/.well-known/agent-card.json") or response.status_code != 200:
            return response
        body = b""
        async for chunk in response.body_iterator:
            body += chunk
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            return Response(
                content=body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )
        if isinstance(payload.get("url"), str):
            payload["url"] = self.public_url
        interfaces = payload.get("supportedInterfaces")
        if isinstance(interfaces, list):
            for item in interfaces:
                if isinstance(item, dict) and "url" in item:
                    item["url"] = self.public_url
        headers = dict(response.headers)
        headers.pop("content-length", None)
        return JSONResponse(payload, status_code=200, headers=headers)


def _advertise_card_url(app: Any, public_url: Optional[str]) -> Any:
    if public_url:
        app.add_middleware(_AdvertiseCardUrlMiddleware, public_url=public_url)
    return app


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


def _build_agency_a2a_app(public_url: Optional[str] = None) -> Any:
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

    return _advertise_card_url(
        _attach_health(
            wrap_a2a_with_thunderid(
                app,
                audience=os.getenv("THUNDERID_AGENCY_AUDIENCE", "http://localhost:8001"),
                required_scopes=["agency:verify"],
            ),
            "agency-a2a",
        ),
        public_url,
    )


def _build_flight_a2a_app(public_url: Optional[str] = None) -> Any:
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

    return _advertise_card_url(
        _attach_health(
            wrap_a2a_with_thunderid(
                app,
                audience=os.getenv("THUNDERID_FLIGHT_AUDIENCE", "http://localhost:8003"),
                required_scopes=["flights:verify"],
            ),
            "flight-a2a",
        ),
        public_url,
    )


@lru_cache(maxsize=1)
def create_agency_a2a_app() -> Any:
    """Lazily build the standalone A2A server for SLBFE agency & fee checks."""
    return _build_agency_a2a_app()


@lru_cache(maxsize=1)
def create_flight_a2a_app() -> Any:
    """Lazily build the standalone A2A server for flight-ticket verification."""
    return _build_flight_a2a_app()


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

    return _attach_health(
        wrap_a2a_with_thunderid(
            app,
            audience=os.getenv("THUNDERID_COORDINATOR_AUDIENCE", "http://localhost:8002"),
            required_scopes=["agent:access"],
        ),
        "coordinator-a2a",
    )


def prepare_api_a2a() -> Any:
    """Build coordinator lifespan plus mounted agency and flight A2A apps."""
    coordinator = create_safemigrate_a2a_app()
    agency = _build_agency_a2a_app(mounted_a2a_url(AGENCY_A2A_MOUNT))
    flight = _build_flight_a2a_app(mounted_a2a_url(FLIGHT_A2A_MOUNT))

    @asynccontextmanager
    async def lifespan(app: Any) -> AsyncIterator[None]:
        async with coordinator.router.lifespan_context(app):
            async with agency.router.lifespan_context(agency):
                async with flight.router.lifespan_context(flight):
                    yield

    return SimpleNamespace(lifespan=lifespan, agency=agency, flight=flight)


def __getattr__(name: str) -> Any:
    """Provide lazy module-level aliases for ASGI servers (e.g. uvicorn)."""
    if name == "agency_a2a_app":
        return create_agency_a2a_app()
    if name == "flight_a2a_app":
        return create_flight_a2a_app()
    if name == "safemigrate_a2a_app":
        return create_safemigrate_a2a_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
