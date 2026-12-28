"""Verification check and feedback endpoints."""

from fastapi import APIRouter, Depends, HTTPException

from carrer_agent.api.schemas import (
    AgencyCheckRequest,
    AgencyCheckResponse,
    AgencyDetailResponse,
    EmergencyHelpResponse,
    FeedbackRequest,
    FeedbackResponse,
    FeeCheckRequest,
    FeeCheckResponse,
    FlightCheckRequest,
    FlightCheckResponse,
    FullCheckRequest,
    FullCheckResponse,
    FullVerificationResponse,
)
from carrer_agent.api.security import require_verify_read
from carrer_agent.repositories import SafeMigrateRepository
from carrer_agent.services.verification_service import (
    run_agency_check,
    run_fee_check,
    run_flight_check,
    run_full_check,
)


def create_checks_router(repo: SafeMigrateRepository) -> APIRouter:
    """Create router for deterministic agency, fee, full checks, and feedback."""
    router = APIRouter()

    @router.get("/agencies/{agency_id}", response_model=AgencyDetailResponse)
    def get_agency(agency_id: str) -> AgencyDetailResponse:
        agency = repo.get_agency_by_id(agency_id)
        if agency is None:
            raise HTTPException(status_code=404, detail="Agency not found")
        return agency

    verify_dep = Depends(require_verify_read())

    @router.post("/check/agency", response_model=AgencyCheckResponse, dependencies=[verify_dep])
    def check_agency_endpoint(req: AgencyCheckRequest) -> AgencyCheckResponse:
        return AgencyCheckResponse.model_validate(run_agency_check(repo, req))

    @router.post("/check/fee", response_model=FeeCheckResponse, dependencies=[verify_dep])
    def check_fee_endpoint(req: FeeCheckRequest) -> FeeCheckResponse:
        return FeeCheckResponse.model_validate(run_fee_check(repo, req))

    @router.post("/check/flight", response_model=FlightCheckResponse, dependencies=[verify_dep])
    def check_flight_endpoint(req: FlightCheckRequest) -> FlightCheckResponse:
        return FlightCheckResponse.model_validate(run_flight_check(repo, req))

    @router.post("/check/full", response_model=FullCheckResponse, dependencies=[verify_dep])
    def full_check_endpoint(req: FullCheckRequest) -> FullCheckResponse:
        payload = run_full_check(repo, req)
        if payload.get("mode") == "emergency_help":
            return EmergencyHelpResponse.model_validate(payload)
        return FullVerificationResponse.model_validate(payload)

    @router.post("/feedback", response_model=FeedbackResponse, dependencies=[verify_dep])
    def submit_feedback(req: FeedbackRequest) -> FeedbackResponse:
        fb_id = repo.record_feedback(req.check_id, helpful=req.helpful, comment=req.comment)
        return FeedbackResponse(feedback_id=fb_id, status="recorded")

    return router
