"""Security dependencies and middleware for SafeMigrate FastAPI."""

import hashlib
import hmac
import os
import time
from collections import defaultdict, deque
from typing import Any, Callable, Optional

from fastapi import Depends, Header, HTTPException, Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp


def _extract_token(x_api_key: Optional[str], authorization: Optional[str]) -> str:
    if x_api_key:
        return x_api_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def require_admin_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> None:
    """Protect /admin/* routes with SAFEMIGRATE_ADMIN_KEY when configured or in production."""
    expected = os.getenv("SAFEMIGRATE_ADMIN_KEY", "").strip()
    env = os.getenv("SAFEMIGRATE_ENV", "development").strip().lower()

    if not expected:
        if env == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Admin API key is not configured for production.",
            )
        return

    provided = _extract_token(x_api_key, authorization)
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin API key.",
        )


def verify_whatsapp_signature(raw_body: bytes, signature_header: Optional[str]) -> bool:
    """Verify Meta X-Hub-Signature-256 when WHATSAPP_APP_SECRET is configured."""
    secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


class SlidingWindowRateLimiter:
    """In-memory per-key sliding-window rate limiter for LLM/A2A endpoints."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        """Raise HTTP 429 if the caller exceeds max_requests in window_seconds."""
        if self.max_requests <= 0:
            return
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._buckets[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again shortly.",
            )
        bucket.append(now)


def get_client_ip(request: Request) -> str:
    """Extract client IP respecting X-Forwarded-For behind a reverse proxy."""
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard HTTP security headers to all API responses."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith(("/check/", "/admin/", "/flights/", "/guidance/", "/identity/", "/ml/")):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _unauthorized(detail: str = "Invalid or missing ThunderID access token.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def require_thunderid_token(audience: str, required_scopes: list[str]) -> Callable[..., None]:
    """FastAPI dependency that verifies a ThunderID bearer token when enabled."""

    def dependency(
        authorization: Optional[str] = Header(default=None, alias="Authorization"),
    ) -> None:
        from carrer_agent.identity.thunderid import thunderid_enabled, verify_access_token

        if not thunderid_enabled():
            return
        token = _extract_token(None, authorization)
        if not token:
            raise _unauthorized()
        try:
            verify_access_token(token, audience=audience, required_scopes=required_scopes)
        except Exception as exc:  # noqa: BLE001 — fail closed on any verification error
            raise _unauthorized() from exc

    return dependency


def api_audience() -> str:
    return os.getenv("THUNDERID_API_AUDIENCE", "http://localhost:8000")


def require_verify_read() -> Callable[..., None]:
    return require_thunderid_token(api_audience(), ["verify:read"])


def require_booking() -> Callable[..., None]:
    """Booking uses the worker verify:read permission after ThunderID sign-in."""
    return require_thunderid_token(api_audience(), ["verify:read"])


def require_agent_access() -> Callable[..., None]:
    return require_thunderid_token(api_audience(), ["agent:access"])


class ThunderIDA2AMiddleware(BaseHTTPMiddleware):
    """Require ThunderID bearer tokens on A2A task calls; leave agent cards public."""

    def __init__(
        self,
        app: ASGIApp,
        audience: str,
        required_scopes: list[str],
    ) -> None:
        super().__init__(app)
        self.audience = audience
        self.required_scopes = required_scopes

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        from carrer_agent.identity.thunderid import thunderid_enabled, verify_access_token

        if not thunderid_enabled():
            return await call_next(request)
        path = request.url.path
        if request.method in ("GET", "HEAD", "OPTIONS") and (
            path.startswith("/.well-known/") or path in ("/health",)
        ):
            return await call_next(request)
        if request.method == "POST" and path in ("/", ""):
            token = _extract_token(None, request.headers.get("authorization"))
            if not token:
                return JSONResponse({"detail": "Invalid or missing ThunderID access token."}, status_code=401)
            try:
                verify_access_token(
                    token, audience=self.audience, required_scopes=self.required_scopes
                )
            except Exception:  # noqa: BLE001
                return JSONResponse({"detail": "Invalid or missing ThunderID access token."}, status_code=401)
        return await call_next(request)


def wrap_a2a_with_thunderid(app: Any, audience: str, required_scopes: list[str]) -> Any:
    """Attach ThunderID A2A middleware to a Starlette A2A application."""
    app.add_middleware(
        ThunderIDA2AMiddleware,
        audience=audience,
        required_scopes=required_scopes,
    )
    return app


# Imported by type checkers / callers that need FastAPI Depends wiring.
RequireVerifyRead = Depends(require_verify_read())
RequireAgentAccess = Depends(require_agent_access())
