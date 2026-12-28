"""Tests for SafeMigrate multi-agent split and A2A protocol support."""

from fastapi.testclient import TestClient
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent

from carrer_agent.a2a_server import agency_a2a_app, create_flight_a2a_app, safemigrate_a2a_app
from carrer_agent.agents import (
    agency_vacancy_agent,
    build_coordinator_agent,
    contract_forensics_agent,
    flight_ticket_agent,
    risk_report_agent,
    safety_triage_agent,
)


def test_specialist_agents_have_focused_tools() -> None:
    """Each specialist agent owns only its domain tools."""
    assert len(safety_triage_agent.tools) == 2
    assert len(agency_vacancy_agent.tools) == 5
    assert len(flight_ticket_agent.tools) == 6
    assert len(contract_forensics_agent.tools) == 2
    assert len(risk_report_agent.tools) == 3


def test_coordinator_registers_all_sub_agents() -> None:
    """Local coordinator attaches all specialist sub-agents."""
    coordinator = build_coordinator_agent(use_remote_a2a=False)
    names = {a.name for a in coordinator.sub_agents}
    assert names == {
        "safety_triage_agent",
        "agency_vacancy_agent",
        "flight_ticket_agent",
        "contract_forensics_agent",
        "cross_validator_agent",
        "risk_report_agent",
    }


def test_coordinator_supports_remote_a2a_sub_agent() -> None:
    """Remote A2A mode wires agency and flight specialists via RemoteA2aAgent."""
    coordinator = build_coordinator_agent(
        use_remote_a2a=True,
        agency_a2a_url="http://localhost:8001",
        flight_a2a_url="http://localhost:8003",
    )
    remote = [a for a in coordinator.sub_agents if a.name == "agency_vacancy_agent"]
    assert len(remote) == 1
    assert isinstance(remote[0], RemoteA2aAgent)
    flight_remote = [a for a in coordinator.sub_agents if a.name == "flight_ticket_agent"]
    assert len(flight_remote) == 1
    assert isinstance(flight_remote[0], RemoteA2aAgent)


def test_a2a_apps_serve_agent_card() -> None:
    """A2A ASGI apps expose standard AgentCard metadata."""
    with TestClient(agency_a2a_app) as client:
        resp = client.get("/.well-known/agent-card.json")
        assert resp.status_code == 200
        card = resp.json()
        assert card["name"] == "agency_vacancy_agent"
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "service": "agency-a2a"}

    with TestClient(safemigrate_a2a_app) as client:
        resp = client.get("/.well-known/agent-card.json")
        assert resp.status_code == 200
        assert resp.json()["name"] == "safemigrate_checker"
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "service": "coordinator-a2a"}

    with TestClient(create_flight_a2a_app()) as client:
        resp = client.get("/.well-known/agent-card.json")
        assert resp.status_code == 200
        assert resp.json()["name"] == "flight_ticket_agent"
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "service": "flight-a2a"}


def test_fastapi_app_mounts_a2a_and_keeps_health() -> None:
    """FastAPI app serves API health plus coordinator and specialist A2A cards."""
    from carrer_agent.api.app import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        card_resp = client.get("/.well-known/agent-card.json")
        assert card_resp.status_code == 200
        assert card_resp.json()["name"] == "safemigrate_checker"

        agency = client.get("/a2a/agency/.well-known/agent-card.json")
        assert agency.status_code == 200
        agency_card = agency.json()
        assert agency_card["name"] == "agency_vacancy_agent"
        assert agency_card["supportedInterfaces"][0]["url"].endswith("/a2a/agency")
        agency_health = client.get("/a2a/agency/health")
        assert agency_health.status_code == 200
        assert agency_health.json() == {"status": "ok", "service": "agency-a2a"}

        flight = client.get("/a2a/flight/.well-known/agent-card.json")
        assert flight.status_code == 200
        flight_card = flight.json()
        assert flight_card["name"] == "flight_ticket_agent"
        assert flight_card["supportedInterfaces"][0]["url"].endswith("/a2a/flight")
        flight_health = client.get("/a2a/flight/health")
        assert flight_health.status_code == 200
        assert flight_health.json() == {"status": "ok", "service": "flight-a2a"}


def test_reported_a2a_url_ignores_loopback_when_railway_domain_is_set(
    monkeypatch,
) -> None:
    """Production identity status should advertise the public API A2A URLs."""
    from carrer_agent.a2a_server import reported_a2a_url

    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "caring-consideration-production-16f7c195.up.railway.app")
    monkeypatch.delenv("SAFEMIGRATE_PUBLIC_API_URL", raising=False)
    monkeypatch.delenv("SAFEMIGRATE_A2A_PUBLIC_HOST", raising=False)

    public = "https://caring-consideration-production-16f7c195.up.railway.app"
    assert reported_a2a_url("coordinator", "http://localhost:8002", "http://localhost:8002") == public
    assert (
        reported_a2a_url("agency", "http://localhost:8001", "http://localhost:8001")
        == f"{public}/a2a/agency"
    )
    assert (
        reported_a2a_url("flight", "", "http://localhost:8003")
        == f"{public}/a2a/flight"
    )
    dedicated = "https://agency-a2a.up.railway.app"
    assert reported_a2a_url("agency", dedicated, "http://localhost:8001") == dedicated
