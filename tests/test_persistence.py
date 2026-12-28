"""Persisted flight bookings and chat traces survive a store reset."""

from datetime import date
from pathlib import Path

from carrer_agent.agents.traces import AgentRunTrace
from carrer_agent.persistence import (
    configure_persistence,
    load_booking,
    load_chat_trace,
    reset_persistence,
    save_chat_trace,
)
from carrer_agent.tools.booking import confirm_payment, hold_booking, reset_booking_store, search_flights


def test_booking_and_trace_survive_new_persistence_engine(tmp_path: Path, monkeypatch) -> None:
    db_url = f"sqlite:///{tmp_path / 'persist.db'}"
    monkeypatch.setenv("SAFEMIGRATE_DATABASE_URL", db_url)
    reset_persistence()
    configure_persistence(db_url)
    reset_booking_store()

    offers = search_flights("DXB", date(2026, 12, 30), 1)
    held = hold_booking(offers[0].offer_id, 1)
    paid = confirm_payment(held.booking_id, "agency_counter")
    save_chat_trace(
        "session-1",
        "web-user",
        AgentRunTrace(
            specialists=["agency_vacancy_agent"],
            tools=["lookup_agency_tool"],
            source_urls=["https://www.slbfe.lk/licensed-recruitment-agencies-in-sri-lanka"],
        ),
    )

    reset_persistence()
    configure_persistence(db_url)
    restored = load_booking(paid.booking_id)
    assert restored is not None
    assert restored.status == "paid"
    assert restored.payment_method == "agency_counter"
    assert "passport" not in restored.model_dump()
    trace = load_chat_trace("session-1")
    assert trace is not None
    assert trace.tools == ["lookup_agency_tool"]
    assert trace.source_urls[0].startswith("https://")
