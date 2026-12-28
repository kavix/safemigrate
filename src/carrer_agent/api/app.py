"""FastAPI gateway wiring modular routers, security middleware, and A2A."""

import os
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from carrer_agent.api.routers.admin import create_admin_router
from carrer_agent.api.routers.agent import create_agent_router
from carrer_agent.api.routers.checks import create_checks_router
from carrer_agent.api.routers.flights import create_flights_router
from carrer_agent.api.routers.guidance import create_guidance_router
from carrer_agent.api.routers.identity import create_identity_router
from carrer_agent.api.routers.ml import create_ml_router
from carrer_agent.api.routers.webhooks import create_webhooks_router
from carrer_agent.persistence import configure_persistence
from carrer_agent.tools.rag import try_enable_pgvector
from carrer_agent.api.schemas import (
    AgencyCheckRequest,
    AgentChatRequest,
    FeedbackRequest,
    FeeCheckRequest,
    FullCheckRequest,
    HealthResponse,
)
from carrer_agent.api.security import (
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    ThunderIDA2AMiddleware,
)
from carrer_agent.repositories import SafeMigrateRepository, get_repository

__all__ = [
    "AgencyCheckRequest",
    "AgentChatRequest",
    "DEFAULT_DEV_CORS_ORIGINS",
    "DEFAULT_PUBLIC_UI_CORS_ORIGINS",
    "FeedbackRequest",
    "FeeCheckRequest",
    "FullCheckRequest",
    "app",
    "create_app",
]

DEFAULT_DEV_CORS_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")
DEFAULT_PUBLIC_UI_CORS_ORIGINS = ("https://kavix.github.io",)


def _cors_origins() -> list[str]:
    """Resolve allowed browser origins from the environment.

    Unset defaults to local development origins plus the public GitHub Pages
    origin. Production allows the GitHub Pages origin unless
    SAFEMIGRATE_CORS_ORIGINS is set.
    An explicitly set (even empty) value is treated as the complete allowlist.
    """
    raw = os.getenv("SAFEMIGRATE_CORS_ORIGINS")
    if raw is None:
        env = os.getenv("SAFEMIGRATE_ENV", "development").strip().lower()
        if env == "production":
            origins = list(DEFAULT_PUBLIC_UI_CORS_ORIGINS)
        else:
            origins = [*DEFAULT_DEV_CORS_ORIGINS, *DEFAULT_PUBLIC_UI_CORS_ORIGINS]
        ui_origin = os.getenv("SAFEMIGRATE_UI_ORIGIN", "").strip().rstrip("/")
        if ui_origin and ui_origin not in origins:
            origins.append(ui_origin)
        return origins

    origins = [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError(
            "SAFEMIGRATE_CORS_ORIGINS must list explicit origins; '*' is not allowed."
        )
    ui_origin = os.getenv("SAFEMIGRATE_UI_ORIGIN", "").strip().rstrip("/")
    if ui_origin and ui_origin not in origins:
        origins.append(ui_origin)
    return origins


def create_app(
    repository: Optional[SafeMigrateRepository] = None,
    mount_a2a: bool = True,
    rate_limiter: Optional[SlidingWindowRateLimiter] = None,
) -> FastAPI:
    """Create the SafeMigrate FastAPI application."""
    a2a_lifespan = None
    a2a_mounts = None
    if mount_a2a:
        from carrer_agent.a2a_server import prepare_api_a2a

        a2a_mounts = prepare_api_a2a()
        a2a_lifespan = a2a_mounts.lifespan

    app = FastAPI(
        title="SafeMigrate API",
        version="0.1.0",
        description="Sri Lanka Migrant Worker Recruitment Checker API",
        lifespan=a2a_lifespan,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        ThunderIDA2AMiddleware,
        audience=os.getenv("THUNDERID_API_AUDIENCE", "http://localhost:8000"),
        required_scopes=["agent:access"],
    )
    # Registered last so CORS is the outermost middleware and its headers are
    # present even on responses produced by the security middleware.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins(),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key", "Authorization"],
        allow_credentials=False,
        max_age=600,
    )

    repo = repository or get_repository()
    configure_persistence()
    try_enable_pgvector()

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok", service="safemigrate")

    app.include_router(create_identity_router())
    app.include_router(create_checks_router(repo))
    app.include_router(create_flights_router())
    app.include_router(create_guidance_router())
    app.include_router(create_ml_router())
    app.include_router(create_admin_router(repo))
    app.include_router(create_agent_router(rate_limiter=rate_limiter))
    app.include_router(create_webhooks_router(repo))

    if a2a_mounts is not None:
        app.mount("/a2a/agency", a2a_mounts.agency)
        app.mount("/a2a/flight", a2a_mounts.flight)

    return app


app = create_app()
