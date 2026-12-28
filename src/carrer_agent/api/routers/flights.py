"""Flight search, booking holds, and demo payment endpoints."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException

from carrer_agent.api.schemas import FlightHoldRequest, FlightPayRequest, FlightSearchRequest
from carrer_agent.api.security import require_verify_read
from carrer_agent.tools.booking import (
    confirm_payment,
    get_booking,
    hold_booking,
    list_destinations,
    search_flights,
)
from carrer_agent.tools.rag import retrieve_guidance


def create_flights_router() -> APIRouter:
    """Create router for Colombo flight search, holds, and payment confirmation."""
    router = APIRouter()
    verify_dep = Depends(require_verify_read())

    @router.get("/flights/destinations", dependencies=[verify_dep])
    def destinations() -> dict:
        return {"origin_airport": "CMB", "destinations": list_destinations()}

    @router.post("/flights/search", dependencies=[verify_dep])
    def search(req: FlightSearchRequest) -> dict:
        try:
            departure = date.fromisoformat(req.departure_date)
            offers = search_flights(req.destination_airport, departure, req.passengers)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        guidance = retrieve_guidance("book travel only after the job and agency check", limit=1)
        return {
            "origin_airport": "CMB",
            "offers": [offer.model_dump(mode="json") for offer in offers],
            "guidance": [hit.model_dump(mode="json") for hit in guidance],
        }

    @router.post("/flights/book", dependencies=[verify_dep])
    def book(req: FlightHoldRequest) -> dict:
        try:
            booking = hold_booking(req.offer_id, req.passengers)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return booking.model_dump(mode="json")

    @router.post("/flights/pay", dependencies=[verify_dep])
    def pay(req: FlightPayRequest) -> dict:
        try:
            booking = confirm_payment(req.booking_id, req.payment_method)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return booking.model_dump(mode="json")

    @router.get("/flights/bookings/{booking_id}", dependencies=[verify_dep])
    def booking_detail(booking_id: str) -> dict:
        booking = get_booking(booking_id)
        if booking is None:
            raise HTTPException(status_code=404, detail="Booking not found")
        return booking.model_dump(mode="json")

    return router
