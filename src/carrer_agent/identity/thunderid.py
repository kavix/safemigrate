"""ThunderID client-credentials, token exchange, and JWKS verification."""

from __future__ import annotations

import os
import ssl
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx
import jwt
from jwt import PyJWKClient

_TOKEN_CACHE: dict[str, tuple[float, str]] = {}
_JWK_CLIENT: Optional[PyJWKClient] = None


@dataclass(frozen=True)
class ThunderIDToken:
    """Verified ThunderID access-token claims used by SafeMigrate."""

    subject: str
    audience: str | list[str]
    scopes: tuple[str, ...]
    client_id: Optional[str]
    raw: dict[str, Any]


def thunderid_enabled() -> bool:
    """Return True when ThunderID verification is switched on."""
    return os.getenv("THUNDERID_ENABLED", "").strip().lower() in ("1", "true", "yes")


def thunderid_base_url() -> str:
    """Return the ThunderID URL used for JWKS and token requests."""
    return os.getenv("THUNDERID_BASE_URL", "https://localhost:8090").rstrip("/")


def thunderid_issuer() -> str:
    """Return the expected ThunderID token issuer."""
    return os.getenv("THUNDERID_ISSUER", thunderid_base_url()).rstrip("/")


def _ssl_verify() -> bool:
    return os.getenv("THUNDERID_VERIFY_SSL", "false").strip().lower() in ("1", "true", "yes")


def _http_client() -> httpx.Client:
    return httpx.Client(verify=_ssl_verify(), timeout=15.0)


def _agent_credentials(agent_name: str) -> tuple[str, str]:
    prefix = agent_name.upper()
    client_id = os.getenv(f"THUNDERID_{prefix}_CLIENT_ID", "").strip()
    client_secret = os.getenv(f"THUNDERID_{prefix}_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(f"ThunderID credentials are not configured for {agent_name}.")
    return client_id, client_secret


def fetch_agent_token(
    agent_name: str,
    *,
    resource: str,
    scope: str,
) -> str:
    """Fetch a client-credentials token for a SafeMigrate agent identity."""
    cache_key = f"{agent_name}|{resource}|{scope}"
    cached = _TOKEN_CACHE.get(cache_key)
    now = time.time()
    if cached and cached[0] > now + 30:
        return cached[1]

    client_id, client_secret = _agent_credentials(agent_name)
    with _http_client() as client:
        response = client.post(
            f"{thunderid_base_url()}/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "resource": resource,
                "scope": scope,
            },
            auth=(client_id, client_secret),
        )
        response.raise_for_status()
        payload = response.json()
    token = str(payload["access_token"])
    expires_in = int(payload.get("expires_in", 300))
    _TOKEN_CACHE[cache_key] = (now + expires_in, token)
    return token


def exchange_agent_token(
    worker_agent: str,
    *,
    subject_token: str,
    actor_token: str,
    resource: str,
    scope: str,
) -> str:
    """Exchange coordinator authority for a downscoped worker-agent token."""
    _ = worker_agent
    client_id, client_secret = _agent_credentials("SAFEMIGRATE_CHECKER")
    with _http_client() as client:
        response = client.post(
            f"{thunderid_base_url()}/oauth2/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
                "subject_token": subject_token,
                "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
                "actor_token": actor_token,
                "actor_token_type": "urn:ietf:params:oauth:token-type:access_token",
                "resource": resource,
                "scope": scope,
            },
            auth=(client_id, client_secret),
        )
        response.raise_for_status()
        return str(response.json()["access_token"])


def reset_thunderid_state() -> None:
    """Clear cached tokens and JWKS clients. Used by tests."""
    global _JWK_CLIENT
    _TOKEN_CACHE.clear()
    _JWK_CLIENT = None


def _jwk_client() -> PyJWKClient:
    global _JWK_CLIENT
    if _JWK_CLIENT is None:
        ssl_context = None if _ssl_verify() else ssl._create_unverified_context()
        _JWK_CLIENT = PyJWKClient(
            f"{thunderid_base_url()}/oauth2/jwks",
            cache_keys=True,
            lifespan=300,
            ssl_context=ssl_context,
        )
    return _JWK_CLIENT


def verify_access_token(
    token: str,
    *,
    audience: str,
    required_scopes: Optional[list[str]] = None,
) -> ThunderIDToken:
    """Verify a ThunderID JWT against JWKS, issuer, audience, expiry, and scopes."""
    signing_key = _jwk_client().get_signing_key_from_jwt(token)
    claims = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256", "RS512", "PS256", "ES256"],
        audience=audience,
        issuer=thunderid_issuer(),
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )
    scopes = tuple(str(claims.get("scope", "")).split())
    missing = [scope for scope in (required_scopes or []) if scope not in scopes]
    if missing:
        raise jwt.InvalidTokenError(f"Token missing required scopes: {', '.join(missing)}")
    return ThunderIDToken(
        subject=str(claims["sub"]),
        audience=claims["aud"],
        scopes=scopes,
        client_id=str(claims["client_id"]) if claims.get("client_id") else None,
        raw=claims,
    )


def identity_status() -> dict[str, Any]:
    """Return a public ThunderID status without exposing client secrets."""
    enabled = thunderid_enabled()
    reachable = False
    if enabled:
        try:
            with _http_client() as client:
                response = client.get(f"{thunderid_base_url()}/oauth2/jwks")
                reachable = response.status_code == 200
        except Exception:  # noqa: BLE001 — status must stay public and fail closed
            reachable = False
    return {
        "enabled": enabled,
        "reachable": reachable,
        "protects_checks": enabled,
        "protects_chat": enabled,
        "protects_booking": enabled,
        "protects_guidance": enabled,
        "worker_login_required": enabled,
        "worker_permissions": {
            "chat": "agent:access",
            "checks": "verify:read",
            "booking": "verify:read",
            "guidance": "verify:read",
        },
    }


_SAFE_MIGRATE_AGENTS: tuple[dict[str, Optional[str]], ...] = (
    {
        "name": "safemigrate_checker",
        "role": "coordinator",
        "a2a_url_env": "SAFEMIGRATE_A2A_URL",
        "default_a2a_url": "http://localhost:8002",
    },
    {
        "name": "agency_vacancy_agent",
        "role": "agency",
        "a2a_url_env": "SAFEMIGRATE_AGENCY_A2A_URL",
        "default_a2a_url": "http://localhost:8001",
    },
    {
        "name": "flight_ticket_agent",
        "role": "flight",
        "a2a_url_env": "SAFEMIGRATE_FLIGHT_A2A_URL",
        "default_a2a_url": "http://localhost:8003",
    },
    {
        "name": "safemigrate_telegram",
        "role": "telegram",
        "a2a_url_env": None,
        "default_a2a_url": None,
    },
    {
        "name": "safemigrate_api",
        "role": "api",
        "a2a_url_env": None,
        "default_a2a_url": None,
    },
)


def _credentials_configured(agent_name: str) -> bool:
    prefix = agent_name.upper()
    client_id = os.getenv(f"THUNDERID_{prefix}_CLIENT_ID", "").strip()
    client_secret = os.getenv(f"THUNDERID_{prefix}_CLIENT_SECRET", "").strip()
    return bool(client_id and client_secret)


def _probe_client() -> httpx.Client:
    return httpx.Client(verify=_ssl_verify(), timeout=3.0)


def _probe_a2a(base_url: str) -> tuple[bool, bool]:
    """Return whether the agent card is public and unauthenticated tasks are rejected."""
    card_public = False
    tasks_require_token = False
    try:
        with _probe_client() as client:
            card = client.get(f"{base_url.rstrip('/')}/.well-known/agent-card.json")
            card_public = card.status_code == 200
            if thunderid_enabled():
                denied = client.post(
                    f"{base_url.rstrip('/')}/",
                    json={"jsonrpc": "2.0", "id": 1, "method": "tasks/get"},
                )
                tasks_require_token = denied.status_code == 401
    except Exception:  # noqa: BLE001 — public status must fail closed
        return False, False
    return card_public, tasks_require_token


def _probe_api() -> tuple[bool, bool]:
    """Return whether the API is reachable and unauthenticated checks are rejected."""
    from carrer_agent.a2a_server import public_api_origin

    audience = (
        public_api_origin()
        or os.getenv("THUNDERID_API_AUDIENCE", "http://localhost:8000")
    ).rstrip("/")
    health_ok = False
    tasks_require_token = False
    try:
        with _probe_client() as client:
            health = client.get(f"{audience}/health")
            health_ok = health.status_code == 200
            if thunderid_enabled():
                denied = client.post(
                    f"{audience}/check/agency",
                    json={"name": "status-probe"},
                )
                tasks_require_token = denied.status_code == 401
    except Exception:  # noqa: BLE001 — public status must fail closed
        return False, False
    return health_ok, tasks_require_token


def agent_identity_status() -> dict[str, Any]:
    """Return public SafeMigrate agent registration and A2A protection status."""
    status = identity_status()
    agents: list[dict[str, Any]] = []
    for spec in _SAFE_MIGRATE_AGENTS:
        name = str(spec["name"])
        role = str(spec["role"])
        a2a_url: Optional[str] = None
        card_public: Optional[bool] = None
        tasks_require_token: Optional[bool] = None
        if spec["default_a2a_url"]:
            env_name = spec["a2a_url_env"]
            configured = os.getenv(env_name, "").strip() if env_name else ""
            from carrer_agent.a2a_server import reported_a2a_url

            a2a_url = reported_a2a_url(role, configured, str(spec["default_a2a_url"]))
            card_public, tasks_require_token = _probe_a2a(a2a_url)
        elif role == "api":
            card_public, tasks_require_token = _probe_api()
        agents.append(
            {
                "name": name,
                "role": role,
                "credentials_configured": _credentials_configured(name),
                "a2a_url": a2a_url,
                "card_public": card_public,
                "tasks_require_token": tasks_require_token,
            }
        )
    return {
        "enabled": status["enabled"],
        "reachable": status["reachable"],
        "agents": agents,
    }


def coordinator_access_token(audience: str, scope: str) -> str:
    """Return a coordinator token for the requested resource and scope."""
    return fetch_agent_token("SAFEMIGRATE_CHECKER", resource=audience, scope=scope)


def delegated_worker_token(
    worker_agent: str,
    *,
    resource: str,
    scope: str,
) -> str:
    """Return a worker token, using token exchange when ThunderID is enabled."""
    coordinator_token = fetch_agent_token(
        "SAFEMIGRATE_CHECKER",
        resource=resource,
        scope=scope,
    )
    try:
        return exchange_agent_token(
            worker_agent,
            subject_token=coordinator_token,
            actor_token=coordinator_token,
            resource=resource,
            scope=scope,
        )
    except Exception:
        return fetch_agent_token(worker_agent, resource=resource, scope=scope)


def build_remote_a2a_agent(
    *,
    name: str,
    description: str,
    agent_card: str,
    audience_env: str,
    default_audience: str,
    scopes: str,
    worker_agent: str,
) -> Any:
    """Build a RemoteA2aAgent that attaches a ThunderID bearer token when enabled."""
    from google.adk.a2a.agent import (
        A2aCardRequestConfig,
        A2aRemoteAgentConfig,
        CardRequestInterceptor,
        RequestInterceptor,
    )
    from google.adk.agents.remote_a2a_agent import RemoteA2aAgent

    if not thunderid_enabled():
        return RemoteA2aAgent(name=name, description=description, agent_card=agent_card)

    audience = os.getenv(audience_env, default_audience)

    async def add_token_to_card_fetch(ctx: Any) -> A2aCardRequestConfig:
        _ = ctx
        token = delegated_worker_token(worker_agent, resource=audience, scope=scopes)
        return A2aCardRequestConfig(headers={"Authorization": f"Bearer {token}"})

    async def add_token_to_request(ctx: Any, a2a_request: Any, parameters: Any) -> tuple[Any, Any]:
        _ = ctx
        token = delegated_worker_token(worker_agent, resource=audience, scope=scopes)
        metadata = dict(getattr(parameters, "request_metadata", None) or {})
        metadata["Authorization"] = f"Bearer {token}"
        parameters.request_metadata = metadata
        return a2a_request, parameters

    return RemoteA2aAgent(
        name=name,
        description=description,
        agent_card=agent_card,
        config=A2aRemoteAgentConfig(
            card_request_interceptors=[CardRequestInterceptor(before_request=add_token_to_card_fetch)],
            request_interceptors=[RequestInterceptor(before_request=add_token_to_request)],
        ),
    )
