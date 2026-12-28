"""Tests for deterministic flight-ticket verification and PII stripping."""

from pathlib import Path

from fastapi.testclient import TestClient

from carrer_agent.api.app import create_app
from carrer_agent.repositories import InMemorySafeMigrateRepository
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository
from carrer_agent.tools.flight import parse_ticket_facts, strip_ticket_pii, verify_flight_ticket
from carrer_agent.tools.scoring import calculate_risk_score


def test_strip_ticket_pii_removes_passport_nic_pnr_and_passenger() -> None:
    raw = (
        "Passenger: John Silva passport N1234567 NIC 199012345678 "
        "PNR ABC123 CMB to DXB UL225"
    )
    cleaned = strip_ticket_pii(raw)
    assert "John Silva" not in cleaned
    assert "N1234567" not in cleaned
    assert "199012345678" not in cleaned
    assert "ABC123" not in cleaned
    facts = parse_ticket_facts(raw)
    assert "John Silva" not in facts.sanitized_text
    assert facts.origin_airport == "CMB"
    assert facts.destination_airport == "DXB"
    assert facts.flight_number == "UL225"


def test_matching_cmb_route_is_cited_and_not_called_safe() -> None:
    repo = InMemorySafeMigrateRepository()
    result = verify_flight_ticket(
        repo,
        ticket_text="SriLankan UL225 CMB DXB 2026-12-30 return ticket",
        country="UAE",
        return_ticket_promised=True,
    )
    assert result.status == "matched"
    assert result.matched_route_id == "rt-cmb-dxb"
    assert result.source_url
    assert all(finding.source_url for finding in result.findings)
    verdict = calculate_risk_score(result.findings, missing_key_data=result.missing_key_data)
    assert verdict.verdict in {
        "No red flags found",
        "Check these points",
        "High risk, do not pay or sign",
        "Could not verify",
    }
    assert "safe" not in verdict.verdict.lower()


def test_country_mismatch_is_high_risk() -> None:
    repo = InMemorySafeMigrateRepository()
    result = verify_flight_ticket(
        repo,
        ticket_text="CMB to DOH QR664",
        country="UAE",
    )
    labels = {finding.label for finding in result.findings}
    assert "destination_country_mismatch" in labels
    assert result.status == "mismatch"
    verdict = calculate_risk_score(result.findings)
    assert verdict.verdict == "Check these points"
    assert verdict.score >= 20


def test_missing_return_ticket_and_extra_fee() -> None:
    repo = InMemorySafeMigrateRepository()
    result = verify_flight_ticket(
        repo,
        ticket_text="CMB DXB one-way UL225 ticket fee 45000 LKR",
        country="UAE",
        return_ticket_promised=True,
    )
    labels = {finding.label for finding in result.findings}
    assert "missing_return_ticket" in labels
    assert "extra_ticket_fee" in labels
    verdict = calculate_risk_score(result.findings)
    assert verdict.verdict == "High risk, do not pay or sign"


def test_unreadable_ticket_could_not_verify() -> None:
    repo = InMemorySafeMigrateRepository()
    result = verify_flight_ticket(repo, ticket_text="ticket will be sent later")
    assert result.status == "could_not_verify"
    assert result.missing_key_data is True
    verdict = calculate_risk_score(result.findings, missing_key_data=True)
    assert verdict.verdict == "Could not verify"


def test_flight_check_endpoint(tmp_path: Path) -> None:
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{tmp_path / 'flight.db'}")
    repo.create_tables()
    repo.seed_if_empty()
    client = TestClient(create_app(repository=repo, mount_a2a=False))
    response = client.post(
        "/check/flight",
        json={
            "ticket_text": "CMB DXB UL225 return ticket",
            "country": "UAE",
            "return_ticket_promised": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["flight"]["facts"]["destination_airport"] == "DXB"
    assert body["verdict"]["verdict"] in {
        "No red flags found",
        "Check these points",
        "High risk, do not pay or sign",
        "Could not verify",
    }
    assert body["flight"]["source_url"]
