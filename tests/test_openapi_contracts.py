"""Typed response models and OpenAPI export for the web UI (issue #68)."""

from pathlib import Path

from fastapi.testclient import TestClient

from carrer_agent.api.app import create_app
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository


def _client(tmp_path: Path) -> TestClient:
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{tmp_path / 'openapi.db'}")
    repo.create_tables()
    repo.seed_if_empty()
    return TestClient(create_app(repository=repo, mount_a2a=False))


def test_openapi_includes_typed_check_responses(tmp_path: Path) -> None:
    schema = _client(tmp_path).get("/openapi.json").json()
    paths = schema["paths"]

    assert "HealthResponse" in schema["components"]["schemas"]
    assert paths["/check/agency"]["post"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert paths["/check/fee"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert paths["/check/full"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert paths["/check/flight"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert paths["/feedback"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert paths["/agent/chat"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert "/identity/status" in paths
    assert "/identity/agents" in paths
    assert "/flights/search" in paths
    assert "/guidance/search" in paths
    assert "/ml/status" in paths
    assert "/ml/classify" in paths
    assert "/agent/traces/{session_id}" in paths
    assert "/admin/evals" in paths


def test_full_check_emergency_and_verification_shapes(tmp_path: Path) -> None:
    client = _client(tmp_path)

    emergency = client.post(
        "/check/full",
        json={"message_text": "My sponsor took my passport", "language": "en", "channel": "web"},
    )
    assert emergency.status_code == 200
    body = emergency.json()
    assert body["mode"] == "emergency_help"
    assert body["contacts"]
    assert any(contact["phone"] == "1989" for contact in body["contacts"])

    verification = client.post(
        "/check/full",
        json={
            "message_text": "Lanka Horizon hospitality job in UAE",
            "agency_name": "Lanka Horizon",
            "agency_phone": "0112345678",
            "country": "UAE",
            "job_title": "Hospitality",
            "fee_lkr": 80000,
            "language": "en",
            "channel": "web",
        },
    )
    assert verification.status_code == 200
    result = verification.json()
    assert result["mode"] == "verification"
    assert result["verdict"]["verdict"] in {
        "No red flags found",
        "Check these points",
        "High risk, do not pay or sign",
        "Could not verify",
    }
    assert result["handoff"]["summary_text"]
