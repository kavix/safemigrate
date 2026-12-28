"""Durable SQL storage for chat traces, flight holds, and bookings."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from threading import Lock
from typing import Any, Optional

from sqlalchemy import Date, DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from carrer_agent.agents.traces import AgentRunTrace

_LOCK = Lock()
_ENGINE = None
_SESSION_FACTORY = None
_CONFIGURED_URL: Optional[str] = None


class PersistBase(DeclarativeBase):
    """Tables that survive process restarts and extra API replicas."""


class FlightSeatHoldRow(PersistBase):
    """Held seat counts per Colombo offer. No passenger identity is stored."""

    __tablename__ = "flight_seat_holds"

    offer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    seats_held: Mapped[int] = mapped_column(Integer, default=0)


class FlightBookingRow(PersistBase):
    """Held or paid booking. Passenger names, PNRs, and card data are never stored."""

    __tablename__ = "flight_bookings"

    booking_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    offer_id: Mapped[str] = mapped_column(String(64), index=True)
    airline: Mapped[str] = mapped_column(String(128))
    flight_number: Mapped[str] = mapped_column(String(16))
    origin_airport: Mapped[str] = mapped_column(String(8))
    destination_airport: Mapped[str] = mapped_column(String(8))
    destination_city: Mapped[str] = mapped_column(String(128))
    destination_country: Mapped[str] = mapped_column(String(128))
    departure_date: Mapped[date] = mapped_column(Date)
    passengers: Mapped[int] = mapped_column(Integer)
    amount_lkr: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), index=True)
    payment_method: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    source_url: Mapped[str] = mapped_column(Text)


class ChatTraceRow(PersistBase):
    """Latest privacy-safe agent trace for a chat session."""

    __tablename__ = "chat_traces"

    session_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(128), index=True)
    channel: Mapped[str] = mapped_column(String(16), default="chat")
    payload: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


def database_url() -> str:
    """Return the configured SafeMigrate database URL."""
    url = (
        os.getenv("SAFEMIGRATE_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or "sqlite:///./safemigrate.db"
    ).strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def async_database_url(url: Optional[str] = None) -> str:
    """Return an async SQLAlchemy URL for ADK DatabaseSessionService."""
    resolved = url or database_url()
    if resolved.startswith("sqlite+aiosqlite://"):
        return resolved
    if resolved.startswith("sqlite:///"):
        return "sqlite+aiosqlite:///" + resolved[len("sqlite:///") :]
    if resolved.startswith("postgresql+psycopg://"):
        return resolved
    if resolved.startswith("postgresql://"):
        return "postgresql+psycopg://" + resolved[len("postgresql://") :]
    return resolved


def configure_persistence(url: Optional[str] = None) -> None:
    """Open the persistence engine and create booking/trace tables."""
    global _ENGINE, _SESSION_FACTORY, _CONFIGURED_URL
    with _LOCK:
        resolved = url or _CONFIGURED_URL or database_url()
        if _ENGINE is not None and _CONFIGURED_URL == resolved:
            return
        connect_args = {"check_same_thread": False} if resolved.startswith("sqlite") else {}
        _ENGINE = create_engine(resolved, connect_args=connect_args, future=True)
        _SESSION_FACTORY = sessionmaker(bind=_ENGINE, expire_on_commit=False)
        PersistBase.metadata.create_all(_ENGINE)
        _CONFIGURED_URL = resolved


def reset_persistence() -> None:
    """Drop cached engine state. Used by tests."""
    global _ENGINE, _SESSION_FACTORY, _CONFIGURED_URL
    with _LOCK:
        if _ENGINE is not None:
            _ENGINE.dispose()
        _ENGINE = None
        _SESSION_FACTORY = None
        _CONFIGURED_URL = None


def _session():
    configure_persistence()
    assert _SESSION_FACTORY is not None
    return _SESSION_FACTORY()


def seats_held(offer_id: str) -> int:
    """Return persisted held seats for one offer."""
    with _session() as session:
        row = session.get(FlightSeatHoldRow, offer_id)
        return int(row.seats_held) if row else 0


def add_seat_hold(offer_id: str, passengers: int) -> None:
    """Increase the persisted hold count for an offer."""
    with _session() as session:
        row = session.get(FlightSeatHoldRow, offer_id)
        if row is None:
            session.add(FlightSeatHoldRow(offer_id=offer_id, seats_held=passengers))
        else:
            row.seats_held += passengers
        session.commit()


def save_booking(booking: Any) -> Any:
    """Insert or replace a booking without passenger identity."""
    with _session() as session:
        session.merge(
            FlightBookingRow(
                booking_id=booking.booking_id,
                offer_id=booking.offer_id,
                airline=booking.airline,
                flight_number=booking.flight_number,
                origin_airport=booking.origin_airport,
                destination_airport=booking.destination_airport,
                destination_city=booking.destination_city,
                destination_country=booking.destination_country,
                departure_date=booking.departure_date,
                passengers=booking.passengers,
                amount_lkr=booking.amount_lkr,
                status=booking.status,
                payment_method=booking.payment_method,
                created_at=booking.created_at,
                paid_at=booking.paid_at,
                source_url=booking.source_url,
            )
        )
        session.commit()
    return booking


def load_booking(booking_id: str) -> Optional[Any]:
    """Return a persisted booking by reference."""
    from carrer_agent.tools.booking import FlightBooking

    with _session() as session:
        row = session.get(FlightBookingRow, booking_id)
        if row is None:
            return None
        return FlightBooking(
            booking_id=row.booking_id,
            offer_id=row.offer_id,
            airline=row.airline,
            flight_number=row.flight_number,
            origin_airport=row.origin_airport,
            destination_airport=row.destination_airport,
            destination_city=row.destination_city,
            destination_country=row.destination_country,
            departure_date=row.departure_date,
            passengers=row.passengers,
            amount_lkr=row.amount_lkr,
            status=row.status,  # type: ignore[arg-type]
            payment_method=row.payment_method,  # type: ignore[arg-type]
            created_at=row.created_at,
            paid_at=row.paid_at,
            source_url=row.source_url,
        )


def clear_bookings() -> None:
    """Delete persisted holds and bookings. Used by tests."""
    configure_persistence()
    with _session() as session:
        session.query(FlightBookingRow).delete()
        session.query(FlightSeatHoldRow).delete()
        session.commit()


def save_chat_trace(session_id: str, user_id: str, trace: AgentRunTrace) -> None:
    """Persist the latest privacy-safe trace for a chat session."""
    with _session() as session:
        session.merge(
            ChatTraceRow(
                session_id=session_id,
                user_id=user_id,
                channel=trace.channel,
                payload=trace.model_dump_json(),
                updated_at=datetime.now(timezone.utc),
            )
        )
        session.commit()


def load_chat_trace(session_id: str) -> Optional[AgentRunTrace]:
    """Return the persisted trace for a chat session."""
    with _session() as session:
        row = session.get(ChatTraceRow, session_id)
        if row is None:
            return None
        return AgentRunTrace.model_validate_json(row.payload)


def persistence_ready() -> bool:
    """Return True when booking and trace tables can be queried."""
    try:
        configure_persistence()
        with _session() as session:
            session.scalars(select(FlightBookingRow.booking_id).limit(1)).first()
        return True
    except Exception:
        return False
