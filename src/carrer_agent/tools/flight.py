"""Deterministic flight-ticket verification for promised migrant-worker travel."""

from __future__ import annotations

import re
from typing import Optional

from carrer_agent.models.schemas import (
    Finding,
    FlightCheckResult,
    FlightRouteRecord,
    FlightTicketFacts,
)
from carrer_agent.repositories.base import SafeMigrateRepository
from carrer_agent.repositories.seed_data import CMB_AIRPORT_SOURCE, SLBFE_COMPLAINT_SOURCE

_IATA_RE = re.compile(r"\b([A-Z]{3})\b")
_FLIGHT_NO_RE = re.compile(r"\b([A-Z]{2}|[A-Z]\d|\d[A-Z])\s?-?\s?(\d{2,4})\b")
_DATE_RE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"\d{1,2}\s(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s\d{2,4})\b",
    re.IGNORECASE,
)
_FEE_RE = re.compile(
    r"(?:ticket(?:\s+fee|\s+charge|\s+cost)?|air\s*ticket)\D{0,20}"
    r"(\d{1,3}(?:,\d{3})+|\d{4,7})\s*(?:LKR|Rs\.?|/=)?",
    re.IGNORECASE,
)
_PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:passport(?:\s*(?:no|number|#))?[:\s-]*)[A-Z0-9]{6,12}\b", re.I), "[passport]"),
    (re.compile(r"\b(?:NIC|national\s*id)[:\s-]*(?:[0-9]{9}[VXvx]|[0-9]{12})\b", re.I), "[nic]"),
    (re.compile(r"\b(?:PNR|booking\s*(?:ref|reference)|record\s*locator)[:\s-]*[A-Z0-9]{5,8}\b", re.I), "[pnr]"),
    (re.compile(r"\b[A-Z0-9]{6}\b(?=\s*(?:PNR|booking))", re.I), "[pnr]"),
    (re.compile(r"\b(?:passenger|pax|name)[:\s-]+[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,3}", re.I), "[passenger]"),
    (re.compile(r"\b\d{9}[VXvx]\b"), "[nic]"),
    (re.compile(r"\b\d{12}\b"), "[nic]"),
]
_NON_AIRPORT_TOKENS = {
    "NIC",
    "PNR",
    "THE",
    "AND",
    "FOR",
    "LKR",
    "USD",
    "VIA",
    "FEE",
}
_FAKE_TICKET_PATTERNS = (
    "pay for ticket first",
    "ticket fee first",
    "dummy ticket",
    "screenshot ticket",
    "pay ticket money",
    "air ticket charge",
    "ticket payment today",
)
_COUNTRY_ALIASES = {
    "uae": "UAE",
    "dubai": "UAE",
    "abu dhabi": "UAE",
    "united arab emirates": "UAE",
    "qatar": "Qatar",
    "doha": "Qatar",
    "saudi": "Saudi Arabia",
    "saudi arabia": "Saudi Arabia",
    "ksa": "Saudi Arabia",
    "kuwait": "Kuwait",
    "oman": "Oman",
    "malaysia": "Malaysia",
    "singapore": "Singapore",
    "korea": "South Korea",
    "south korea": "South Korea",
    "japan": "Japan",
}


def strip_ticket_pii(text: str) -> str:
    """Remove passenger names, passport/NIC numbers, and PNRs from ticket text."""
    cleaned = text or ""
    for pattern, replacement in _PII_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def _normalize_country(country: Optional[str]) -> Optional[str]:
    if not country:
        return None
    key = country.strip().lower()
    return _COUNTRY_ALIASES.get(key, country.strip())


def parse_ticket_facts(ticket_text: str) -> FlightTicketFacts:
    """Extract airline, flight number, airports, date, and trip type from ticket text."""
    sanitized = strip_ticket_pii(ticket_text or "")
    upper = sanitized.upper()
    airports = [code for code in _IATA_RE.findall(upper) if code not in _NON_AIRPORT_TOKENS]
    origin = "CMB" if "CMB" in airports else (airports[0] if airports else None)
    destination = None
    for code in airports:
        if code != origin:
            destination = code
            break

    flight_match = _FLIGHT_NO_RE.search(upper)
    flight_number = None
    airline = None
    if flight_match:
        flight_number = f"{flight_match.group(1)}{flight_match.group(2)}"
        airline = flight_match.group(1)

    date_match = _DATE_RE.search(sanitized)
    trip_type = None
    lowered = sanitized.lower()
    if any(token in lowered for token in ("return ticket", "round trip", "two-way", "return flight")):
        trip_type = "return"
    elif any(token in lowered for token in ("one way", "one-way", "oneway")):
        trip_type = "one_way"

    fee_match = _FEE_RE.search(sanitized)
    ticket_fee = None
    if fee_match:
        ticket_fee = float(fee_match.group(1).replace(",", ""))

    readable = bool(origin or destination or flight_number)
    return FlightTicketFacts(
        airline=airline,
        flight_number=flight_number,
        origin_airport=origin,
        destination_airport=destination,
        departure_date=date_match.group(1) if date_match else None,
        trip_type=trip_type,
        ticket_fee_lkr=ticket_fee,
        sanitized_text=sanitized,
        readable=readable,
    )


def _match_route(
    routes: list[FlightRouteRecord],
    origin: Optional[str],
    destination: Optional[str],
) -> Optional[FlightRouteRecord]:
    if not origin or not destination:
        return None
    origin_u = origin.upper()
    dest_u = destination.upper()
    for route in routes:
        if route.origin_airport.upper() == origin_u and route.destination_airport.upper() == dest_u:
            return route
    return None


def verify_flight_ticket(
    repository: SafeMigrateRepository,
    ticket_text: str,
    country: Optional[str] = None,
    return_ticket_promised: Optional[bool] = None,
    ticket_fee_lkr: Optional[float] = None,
) -> FlightCheckResult:
    """Verify promised ticket route, return-ticket promise, and extra ticket fees."""
    facts = parse_ticket_facts(ticket_text)
    findings: list[Finding] = []
    missing_key_data = False
    expected_country = _normalize_country(country)
    routes = repository.list_flight_routes()
    matched = _match_route(routes, facts.origin_airport, facts.destination_airport)
    source_url = matched.source_url if matched else CMB_AIRPORT_SOURCE
    fee = ticket_fee_lkr if ticket_fee_lkr is not None else facts.ticket_fee_lkr
    lowered = facts.sanitized_text.lower()

    if not facts.readable:
        missing_key_data = True
        findings.append(
            Finding(
                checker="flight",
                label="unreadable_ticket",
                severity="warning",
                points=0,
                evidence_text="Ticket text did not include a readable route or flight number.",
                source_url=CMB_AIRPORT_SOURCE,
            )
        )

    if facts.origin_airport and facts.origin_airport != "CMB":
        findings.append(
            Finding(
                checker="flight",
                label="unexpected_origin_airport",
                severity="warning",
                points=15,
                evidence_text=(
                    f"Ticket origin is {facts.origin_airport}, not Colombo CMB. "
                    "Confirm the departure airport before paying or travelling."
                ),
                source_url=CMB_AIRPORT_SOURCE,
            )
        )

    if facts.readable and not matched:
        missing_key_data = True
        findings.append(
            Finding(
                checker="flight",
                label="unknown_flight_route",
                severity="warning",
                points=20,
                evidence_text=(
                    f"No seeded CMB route matches {facts.origin_airport or '?'}→"
                    f"{facts.destination_airport or '?'}."
                ),
                source_url=CMB_AIRPORT_SOURCE,
            )
        )

    route_country = matched.destination_country if matched else None
    if expected_country and route_country and expected_country.lower() != route_country.lower():
        findings.append(
            Finding(
                checker="flight",
                label="destination_country_mismatch",
                severity="high",
                points=30,
                evidence_text=(
                    f"Ticket destination {facts.destination_airport} is in {route_country}, "
                    f"but the job offer is for {expected_country}."
                ),
                source_url=source_url,
            )
        )

    promised_return = return_ticket_promised
    if promised_return is None and "return ticket" in lowered:
        promised_return = True
    if promised_return is True and facts.trip_type == "one_way":
        findings.append(
            Finding(
                checker="flight",
                label="missing_return_ticket",
                severity="high",
                points=25,
                evidence_text="A return ticket was promised, but the ticket details are one-way only.",
                source_url=SLBFE_COMPLAINT_SOURCE,
            )
        )
    elif promised_return is True and facts.trip_type is None and facts.readable:
        findings.append(
            Finding(
                checker="flight",
                label="return_ticket_unconfirmed",
                severity="warning",
                points=15,
                evidence_text="A return ticket was promised, but the ticket text does not confirm a return sector.",
                source_url=SLBFE_COMPLAINT_SOURCE,
            )
        )

    if fee is not None and fee > 0:
        findings.append(
            Finding(
                checker="flight",
                label="extra_ticket_fee",
                severity="high",
                points=25,
                evidence_text=(
                    f"An extra ticket fee of {fee:,.0f} LKR was requested. "
                    "Confirm whether travel costs are already covered by the employer or SLBFE job order."
                ),
                source_url=SLBFE_COMPLAINT_SOURCE,
            )
        )

    for pattern in _FAKE_TICKET_PATTERNS:
        if pattern in lowered:
            findings.append(
                Finding(
                    checker="flight",
                    label="fake_or_prepaid_ticket_pattern",
                    severity="high",
                    points=30,
                    evidence_text=f"Ticket text contains a high-risk pattern: '{pattern}'.",
                    source_url=SLBFE_COMPLAINT_SOURCE,
                )
            )
            break

    if matched and not any(f.severity in ("high", "critical") for f in findings):
        findings.append(
            Finding(
                checker="flight",
                label="route_matched",
                severity="info",
                points=0,
                evidence_text=(
                    f"Ticket route {matched.origin_airport}→{matched.destination_airport} "
                    f"matches a known CMB service to {matched.destination_country}."
                ),
                source_url=matched.source_url,
                source_date=matched.last_updated.isoformat(),
            )
        )

    status: str
    if missing_key_data and not matched:
        status = "could_not_verify"
    elif any(f.label == "destination_country_mismatch" for f in findings):
        status = "mismatch"
    elif matched:
        status = "matched"
    else:
        status = "could_not_verify"

    return FlightCheckResult(
        status=status,  # type: ignore[arg-type]
        facts=facts,
        matched_route_id=matched.id if matched else None,
        destination_country=route_country or expected_country,
        missing_key_data=missing_key_data,
        findings=findings,
        source_url=source_url,
    )
