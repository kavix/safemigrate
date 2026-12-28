"""Tests for ThunderID token verification, A2A protection, and token exchange."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from carrer_agent.api.app import create_app
from carrer_agent.identity.thunderid import exchange_agent_token, reset_thunderid_state, verify_access_token
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository

ISSUER = "https://localhost:8090"
API_AUDIENCE = "http://localhost:8000"


class _SigningKey:
    def __init__(self, key: Any) -> None:
        self.key = key


class _FakeJwkClient:
    def __init__(self, key: Any) -> None:
        self._key = key

    def get_signing_key_from_jwt(self, token: str) -> _SigningKey:
        _ = token
        return _SigningKey(self._key)


def _rsa_pair() -> tuple[Any, Any]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


def _mint_token(private_key: Any, *, audience: str, scope: str, issuer: str = ISSUER) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "iss": issuer,
            "aud": audience,
            "sub": "safemigrate-test",
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "scope": scope,
            "client_id": "test-client",
        },
        private_key,
        algorithm="RS256",
    )


def _client(tmp_path: Path) -> TestClient:
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{tmp_path / 'tid.db'}")
    repo.create_tables()
    repo.seed_if_empty()
    return TestClient(create_app(repository=repo, mount_a2a=False))


def test_verify_access_token_accepts_valid_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    private_key, public_key = _rsa_pair()
    monkeypatch.setattr(
        "carrer_agent.identity.thunderid._jwk_client",
        lambda: _FakeJwkClient(public_key),
    )
    token = _mint_token(private_key, audience=API_AUDIENCE, scope="verify:read")
    verified = verify_access_token(token, audience=API_AUDIENCE, required_scopes=["verify:read"])
    assert verified.subject == "safemigrate-test"
    assert "verify:read" in verified.scopes


def test_verify_access_token_rejects_missing_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    private_key, public_key = _rsa_pair()
    monkeypatch.setattr(
        "carrer_agent.identity.thunderid._jwk_client",
        lambda: _FakeJwkClient(public_key),
    )
    token = _mint_token(private_key, audience=API_AUDIENCE, scope="agent:access")
    with pytest.raises(jwt.InvalidTokenError):
        verify_access_token(token, audience=API_AUDIENCE, required_scopes=["verify:read"])


def test_protected_endpoints_reject_missing_and_invalid_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("THUNDERID_ENABLED", "true")
    client = _client(tmp_path)
    assert client.get("/health").status_code == 200
    missing = client.post("/check/agency", json={"name": "Lanka Horizon"})
    assert missing.status_code == 401
    fee = client.post(
        "/check/fee",
        json={"country": "UAE", "job_category": "Hospitality", "amount_lkr": 1000},
    )
    assert fee.status_code == 401
    full = client.post("/check/full", json={"message_text": "Lanka Horizon UAE job"})
    assert full.status_code == 401
    invalid = client.post(
        "/check/flight",
        json={"ticket_text": "CMB DXB UL225"},
        headers={"Authorization": "Bearer not-a-token"},
    )
    assert invalid.status_code == 401
    chat = client.post("/agent/chat", json={"message": "Check this agency"})
    assert chat.status_code == 401
    traces = client.get("/agent/traces/missing-session")
    assert traces.status_code == 401
    feedback = client.post("/feedback", json={"check_id": 1, "helpful": True})
    assert feedback.status_code == 401
    search = client.post(
        "/flights/search",
        json={"destination_airport": "DXB", "departure_date": "2026-12-30", "passengers": 1},
    )
    assert search.status_code == 401
    guidance = client.post("/guidance/search", json={"query": "agency license"})
    assert guidance.status_code == 401
    classified = client.post("/ml/classify", json={"text": "check this agency"})
    assert classified.status_code == 401
    assert client.get("/ml/status").status_code == 200
    assert client.get("/identity/status").status_code == 200
    monkeypatch.setattr("carrer_agent.identity.thunderid._probe_a2a", lambda _url: (True, True))
    monkeypatch.setattr("carrer_agent.identity.thunderid._probe_api", lambda: (True, True))
    assert client.get("/identity/agents").status_code == 200


def test_protected_check_accepts_mocked_valid_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    private_key, public_key = _rsa_pair()
    monkeypatch.setenv("THUNDERID_ENABLED", "true")
    monkeypatch.setattr(
        "carrer_agent.identity.thunderid._jwk_client",
        lambda: _FakeJwkClient(public_key),
    )
    token = _mint_token(private_key, audience=API_AUDIENCE, scope="verify:read")
    client = _client(tmp_path)
    response = client.post(
        "/check/agency",
        json={"name": "Lanka Horizon", "phone": "0112345678"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["agency"]["agency_id"] == "ag-001"


def test_a2a_task_calls_require_token_but_agent_card_stays_public(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from carrer_agent.a2a_server import create_flight_a2a_app

    monkeypatch.setenv("THUNDERID_ENABLED", "true")
    create_flight_a2a_app.cache_clear()
    app = create_flight_a2a_app()
    with TestClient(app) as client:
        card = client.get("/.well-known/agent-card.json")
        assert card.status_code == 200
        assert card.json()["name"] == "flight_ticket_agent"
        denied = client.post("/", json={"jsonrpc": "2.0", "id": 1, "method": "tasks/get"})
        assert denied.status_code == 401
    create_flight_a2a_app.cache_clear()


def test_token_exchange_requests_narrower_audience_and_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class _FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, str]:
            return {"access_token": "exchanged-token"}

    class _FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            _ = (args, kwargs)

        def __enter__(self) -> "_FakeClient":
            return self

        def __exit__(self, *args: Any) -> None:
            _ = args

        def post(self, url: str, data: dict[str, str], auth: tuple[str, str]) -> _FakeResponse:
            captured["url"] = url
            captured["data"] = data
            captured["auth"] = auth
            return _FakeResponse()

    monkeypatch.setenv("THUNDERID_SAFEMIGRATE_CHECKER_CLIENT_ID", "coord-id")
    monkeypatch.setenv("THUNDERID_SAFEMIGRATE_CHECKER_CLIENT_SECRET", "coord-secret")
    monkeypatch.setattr("carrer_agent.identity.thunderid.httpx.Client", _FakeClient)
    reset_thunderid_state()

    token = exchange_agent_token(
        "flight_ticket_agent",
        subject_token="coordinator-token",
        actor_token="coordinator-token",
        resource="http://localhost:8003",
        scope="flights:verify",
    )
    assert token == "exchanged-token"
    assert captured["url"].endswith("/oauth2/token")
    assert captured["data"]["grant_type"] == "urn:ietf:params:oauth:grant-type:token-exchange"
    assert captured["data"]["resource"] == "http://localhost:8003"
    assert captured["data"]["scope"] == "flights:verify"
    assert captured["auth"] == ("coord-id", "coord-secret")
