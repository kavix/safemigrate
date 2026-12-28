"""Flight booking, payment confirmation, and official guidance retrieval."""

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from carrer_agent.api.app import create_app
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository
from carrer_agent.tools.adk_tools import retrieve_official_guidance_tool, search_flights_tool
from carrer_agent.persistence import configure_persistence, reset_persistence
from carrer_agent.tools.booking import reset_booking_store, search_flights
from carrer_agent.tools.rag import retrieve_guidance


def _client(tmp_path: Path) -> TestClient:
    db_url = f"sqlite:///{tmp_path / 'booking.db'}"
    repo = SqlSafeMigrateRepository(database_url=db_url)
    repo.create_tables()
    repo.seed_if_empty()
    reset_persistence()
    configure_persistence(db_url)
    reset_booking_store()
    return TestClient(create_app(repository=repo, mount_a2a=False))


def test_search_hold_and_pay_without_pii(tmp_path: Path) -> None:
    client = _client(tmp_path)
    search = client.post(
        "/flights/search",
        json={"destination_airport": "DXB", "departure_date": "2026-12-30", "passengers": 1},
    )
    assert search.status_code == 200
    offers = search.json()["offers"]
    assert offers
    assert offers[0]["origin_airport"] == "CMB"
    assert "passport" not in offers[0]
    assert "card" not in offers[0]

    hold = client.post("/flights/book", json={"offer_id": offers[0]["offer_id"], "passengers": 1})
    assert hold.status_code == 200
    booking = hold.json()
    assert booking["status"] == "held"
    assert booking["booking_id"].startswith("SM-")
    assert "card" not in booking

    paid = client.post(
        "/flights/pay",
        json={"booking_id": booking["booking_id"], "payment_method": "bank_transfer"},
    )
    assert paid.status_code == 200
    assert paid.json()["status"] == "paid"
    assert paid.json()["payment_method"] == "bank_transfer"


def test_guidance_retrieval_cites_official_sources() -> None:
    hits = retrieve_guidance("agency asked me to hand over my passport")
    assert hits
    assert any("passport" in hit.text.lower() for hit in hits)
    assert all(hit.source_url.startswith("https://") for hit in hits)
    tool = retrieve_official_guidance_tool("recruitment fee eZ Cash")
    assert tool["hits"]
    assert "1989" in tool["disclaimer"]


def test_identity_status_is_public(tmp_path: Path) -> None:
    client = _client(tmp_path)
    status = client.get("/identity/status")
    assert status.status_code == 200
    body = status.json()
    assert body["worker_login_required"] is False
    assert body["worker_permissions"]["chat"] == "agent:access"
    assert body["worker_permissions"]["checks"] == "verify:read"
    assert body["worker_permissions"]["booking"] == "verify:read"
    assert "secret" not in str(body).lower()


def test_identity_status_requires_worker_login_when_thunderid_enabled(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("THUNDERID_ENABLED", "true")
    client = _client(tmp_path)
    body = client.get("/identity/status").json()
    assert body["worker_login_required"] is True
    assert body["worker_permissions"]["chat"] == "agent:access"


def test_identity_agents_is_public_and_hides_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("THUNDERID_SAFEMIGRATE_CHECKER_CLIENT_ID", "coord-id")
    monkeypatch.setenv("THUNDERID_SAFEMIGRATE_CHECKER_CLIENT_SECRET", "coord-secret")
    monkeypatch.setattr(
        "carrer_agent.identity.thunderid._probe_a2a",
        lambda _url: (True, True),
    )
    monkeypatch.setattr(
        "carrer_agent.identity.thunderid._probe_api",
        lambda: (True, False),
    )
    client = _client(tmp_path)
    response = client.get("/identity/agents")
    assert response.status_code == 200
    body = response.json()
    names = [agent["name"] for agent in body["agents"]]
    assert names == [
        "safemigrate_checker",
        "agency_vacancy_agent",
        "flight_ticket_agent",
        "safemigrate_telegram",
        "safemigrate_api",
    ]
    checker = body["agents"][0]
    assert checker["credentials_configured"] is True
    assert checker["card_public"] is True
    assert checker["tasks_require_token"] is True
    telegram = body["agents"][3]
    assert telegram["a2a_url"] is None
    assert telegram["card_public"] is None
    dumped = str(body).lower()
    assert "coord-secret" not in dumped
    assert "coord-id" not in dumped
    assert "client_secret" not in dumped
    assert "client_id" not in dumped


def test_search_flights_tool_returns_cmb_offers() -> None:
    reset_booking_store()
    result = search_flights_tool("DXB", "2026-12-30", 1)
    assert result["offers"]
    assert search_flights("DXB", date(2026, 12, 30), 1)
