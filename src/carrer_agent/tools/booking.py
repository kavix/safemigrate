"""Colombo flight search, booking holds, and demo payment confirmation."""

from __future__ import annotations

from datetime import date, datetime, timezone
from threading import Lock
from typing import Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from carrer_agent.repositories.seed_data import CMB_AIRPORT_SOURCE

PaymentMethod = Literal["agency_counter", "bank_transfer"]
BookingStatus = Literal["held", "paid"]


class FlightOffer(BaseModel):
    """One searchable Colombo departure."""

    offer_id: str
    airline: str
    flight_number: str
    origin_airport: str = "CMB"
    destination_airport: str
    destination_city: str
    destination_country: str
    departure_date: date
    departure_time: str
    arrival_time: str
    fare_lkr: int
    seats_left: int
    source_url: str = CMB_AIRPORT_SOURCE


class FlightBooking(BaseModel):
    """A held or paid booking. Passenger names and card details are never stored."""

    booking_id: str
    offer_id: str
    airline: str
    flight_number: str
    origin_airport: str
    destination_airport: str
    destination_city: str
    destination_country: str
    departure_date: date
    passengers: int
    amount_lkr: int
    status: BookingStatus
    payment_method: Optional[PaymentMethod] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    paid_at: Optional[datetime] = None
    source_url: str = CMB_AIRPORT_SOURCE


_SCHEDULE: list[dict[str, str | int]] = [
    {"airline": "SriLankan Airlines", "flight_number": "UL225", "destination_airport": "DXB", "destination_city": "Dubai", "destination_country": "UAE", "departure_time": "04:20", "arrival_time": "07:05", "fare_lkr": 78500, "seats_left": 9},
    {"airline": "Emirates", "flight_number": "EK651", "destination_airport": "DXB", "destination_city": "Dubai", "destination_country": "UAE", "departure_time": "10:15", "arrival_time": "13:00", "fare_lkr": 92400, "seats_left": 6},
    {"airline": "flydubai", "flight_number": "FZ559", "destination_airport": "DXB", "destination_city": "Dubai", "destination_country": "UAE", "departure_time": "21:40", "arrival_time": "00:25", "fare_lkr": 69800, "seats_left": 12},
    {"airline": "Etihad Airways", "flight_number": "EY396", "destination_airport": "AUH", "destination_city": "Abu Dhabi", "destination_country": "UAE", "departure_time": "03:10", "arrival_time": "06:00", "fare_lkr": 81200, "seats_left": 8},
    {"airline": "Air Arabia", "flight_number": "G9492", "destination_airport": "SHJ", "destination_city": "Sharjah", "destination_country": "UAE", "departure_time": "19:05", "arrival_time": "21:50", "fare_lkr": 65400, "seats_left": 11},
    {"airline": "Qatar Airways", "flight_number": "QR664", "destination_airport": "DOH", "destination_city": "Doha", "destination_country": "Qatar", "departure_time": "09:40", "arrival_time": "12:15", "fare_lkr": 86800, "seats_left": 7},
    {"airline": "Saudia", "flight_number": "SV781", "destination_airport": "RUH", "destination_city": "Riyadh", "destination_country": "Saudi Arabia", "departure_time": "02:30", "arrival_time": "06:10", "fare_lkr": 95600, "seats_left": 5},
    {"airline": "SriLankan Airlines", "flight_number": "UL265", "destination_airport": "JED", "destination_city": "Jeddah", "destination_country": "Saudi Arabia", "departure_time": "08:55", "arrival_time": "12:20", "fare_lkr": 88900, "seats_left": 10},
    {"airline": "Kuwait Airways", "flight_number": "KU362", "destination_airport": "KWI", "destination_city": "Kuwait City", "destination_country": "Kuwait", "departure_time": "11:20", "arrival_time": "14:35", "fare_lkr": 90100, "seats_left": 6},
    {"airline": "Oman Air", "flight_number": "WY226", "destination_airport": "MCT", "destination_city": "Muscat", "destination_country": "Oman", "departure_time": "16:45", "arrival_time": "19:30", "fare_lkr": 74200, "seats_left": 8},
    {"airline": "Malaysia Airlines", "flight_number": "MH603", "destination_airport": "KUL", "destination_city": "Kuala Lumpur", "destination_country": "Malaysia", "departure_time": "23:50", "arrival_time": "06:40", "fare_lkr": 67800, "seats_left": 14},
    {"airline": "Singapore Airlines", "flight_number": "SQ469", "destination_airport": "SIN", "destination_city": "Singapore", "destination_country": "Singapore", "departure_time": "01:15", "arrival_time": "07:50", "fare_lkr": 83400, "seats_left": 9},
    {"airline": "Korean Air", "flight_number": "KE473", "destination_airport": "ICN", "destination_city": "Seoul", "destination_country": "South Korea", "departure_time": "00:40", "arrival_time": "09:15", "fare_lkr": 112000, "seats_left": 4},
    {"airline": "SriLankan Airlines", "flight_number": "UL454", "destination_airport": "NRT", "destination_city": "Tokyo", "destination_country": "Japan", "departure_time": "00:10", "arrival_time": "08:55", "fare_lkr": 128500, "seats_left": 5},
]


_lock = Lock()


def reset_booking_store() -> None:
    """Clear persisted offers and bookings. Used by tests."""
    from carrer_agent.persistence import clear_bookings, configure_persistence

    configure_persistence()
    clear_bookings()


def _held_seats(offer_id: str) -> int:
    from carrer_agent.persistence import seats_held

    return seats_held(offer_id)


def _offer_from_row(row: dict[str, str | int], departure_date: date) -> FlightOffer:
    flight_number = str(row["flight_number"])
    offer_id = f"{flight_number}-{departure_date.isoformat()}"
    held = _held_seats(offer_id)
    seats_left = max(0, int(row["seats_left"]) - held)
    return FlightOffer(
        offer_id=offer_id,
        airline=str(row["airline"]),
        flight_number=flight_number,
        destination_airport=str(row["destination_airport"]),
        destination_city=str(row["destination_city"]),
        destination_country=str(row["destination_country"]),
        departure_date=departure_date,
        departure_time=str(row["departure_time"]),
        arrival_time=str(row["arrival_time"]),
        fare_lkr=int(row["fare_lkr"]),
        seats_left=seats_left,
    )


def search_flights(
    destination_airport: str,
    departure_date: date,
    passengers: int = 1,
) -> list[FlightOffer]:
    """Return Colombo departures for a destination and date."""
    airport = destination_airport.strip().upper()
    if passengers < 1 or passengers > 9:
        raise ValueError("Passenger count must be between 1 and 9.")
    with _lock:
        offers = [
            _offer_from_row(row, departure_date)
            for row in _SCHEDULE
            if str(row["destination_airport"]) == airport
        ]
    return [offer for offer in offers if offer.seats_left >= passengers]


def get_offer(offer_id: str) -> Optional[FlightOffer]:
    """Return one offer if the identifier matches a known schedule row."""
    try:
        flight_number, date_text = offer_id.rsplit("-", 3)[0], offer_id[-10:]
        departure_date = date.fromisoformat(date_text)
    except ValueError:
        return None
    with _lock:
        for row in _SCHEDULE:
            if str(row["flight_number"]) == flight_number:
                offer = _offer_from_row(row, departure_date)
                return offer if offer.offer_id == offer_id else None
    return None


def hold_booking(offer_id: str, passengers: int = 1) -> FlightBooking:
    """Hold seats without collecting passenger names or identity documents."""
    if passengers < 1 or passengers > 9:
        raise ValueError("Passenger count must be between 1 and 9.")
    with _lock:
        offer = None
        try:
            flight_number = offer_id.rsplit("-", 3)[0]
            departure_date = date.fromisoformat(offer_id[-10:])
        except ValueError as exc:
            raise ValueError("Unknown flight offer.") from exc
        for row in _SCHEDULE:
            if str(row["flight_number"]) == flight_number:
                offer = _offer_from_row(row, departure_date)
                break
        if offer is None or offer.offer_id != offer_id:
            raise ValueError("Unknown flight offer.")
        if offer.seats_left < passengers:
            raise ValueError("Not enough seats left on this flight.")
        from carrer_agent.persistence import add_seat_hold, save_booking

        add_seat_hold(offer_id, passengers)
        booking = FlightBooking(
            booking_id=f"SM-{uuid4().hex[:8].upper()}",
            offer_id=offer.offer_id,
            airline=offer.airline,
            flight_number=offer.flight_number,
            origin_airport=offer.origin_airport,
            destination_airport=offer.destination_airport,
            destination_city=offer.destination_city,
            destination_country=offer.destination_country,
            departure_date=offer.departure_date,
            passengers=passengers,
            amount_lkr=offer.fare_lkr * passengers,
            status="held",
        )
        return save_booking(booking)


def get_booking(booking_id: str) -> Optional[FlightBooking]:
    """Return a booking by reference."""
    from carrer_agent.persistence import load_booking

    with _lock:
        booking = load_booking(booking_id)
        return booking.model_copy() if booking else None


def confirm_payment(booking_id: str, payment_method: PaymentMethod) -> FlightBooking:
    """Confirm a demo payment without storing card numbers or bank credentials."""
    if payment_method not in ("agency_counter", "bank_transfer"):
        raise ValueError("Choose agency counter or bank transfer.")
    from carrer_agent.persistence import load_booking, save_booking

    with _lock:
        booking = load_booking(booking_id)
        if booking is None:
            raise ValueError("Booking not found.")
        if booking.status == "paid":
            return booking.model_copy()
        paid = booking.model_copy(
            update={
                "status": "paid",
                "payment_method": payment_method,
                "paid_at": datetime.now(timezone.utc),
            }
        )
        return save_booking(paid).model_copy()


def list_destinations() -> list[dict[str, str]]:
    """Return unique Colombo destinations available for search."""
    seen: dict[str, dict[str, str]] = {}
    for row in _SCHEDULE:
        airport = str(row["destination_airport"])
        seen[airport] = {
            "airport": airport,
            "city": str(row["destination_city"]),
            "country": str(row["destination_country"]),
        }
    return list(seen.values())
