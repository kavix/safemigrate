"""HTTP request and response schemas for the SafeMigrate FastAPI gateway."""

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field

from carrer_agent.models.schemas import (
    AgencyLookupResult,
    AgencyRecord,
    ContractExtractionResult,
    EmergencyCheckResult,
    FeeCheckResult,
    FlightCheckResult,
    HandoffSummary,
    OfficialContact,
    RiskVerdict,
)


class AgencyCheckRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    channel: str = "api"
    language: str = "en"


class FeeCheckRequest(BaseModel):
    country: str
    job_category: str
    amount_lkr: float
    channel: str = "api"
    language: str = "en"


class FlightCheckRequest(BaseModel):
    ticket_text: str
    country: Optional[str] = None
    return_ticket_promised: Optional[bool] = None
    ticket_fee_lkr: Optional[float] = None
    channel: str = "api"
    language: str = "en"


class FullCheckRequest(BaseModel):
    message_text: str = ""
    agency_name: Optional[str] = None
    agency_phone: Optional[str] = None
    country: Optional[str] = None
    job_title: Optional[str] = None
    employer: Optional[str] = None
    fee_lkr: Optional[float] = None
    contract: Optional[ContractExtractionResult] = None
    ticket_text: Optional[str] = None
    return_ticket_promised: Optional[bool] = None
    ticket_fee_lkr: Optional[float] = None
    channel: str = "web"
    language: str = "en"


class FeedbackRequest(BaseModel):
    check_id: int
    helpful: bool
    comment: Optional[str] = None


class AgentChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    user_id: str = "web-user"


class HealthResponse(BaseModel):
    status: str
    service: str


class AgencyCheckResponse(BaseModel):
    check_id: int
    agency: AgencyLookupResult
    verdict: RiskVerdict


class FeeCheckResponse(BaseModel):
    check_id: int
    fee: FeeCheckResult
    verdict: RiskVerdict


class FlightCheckResponse(BaseModel):
    check_id: int
    flight: FlightCheckResult
    verdict: RiskVerdict


class FullVerificationResponse(BaseModel):
    mode: Literal["verification"]
    check_id: int
    verdict: RiskVerdict
    handoff: HandoffSummary


class EmergencyHelpResponse(BaseModel):
    mode: Literal["emergency_help"]
    emergency: EmergencyCheckResult
    contacts: list[OfficialContact]


FullCheckResponse = Annotated[
    Union[FullVerificationResponse, EmergencyHelpResponse],
    Field(discriminator="mode"),
]


class FeedbackResponse(BaseModel):
    feedback_id: int
    status: str


class AgentChatResponse(BaseModel):
    session_id: str
    reply: str


# Re-export domain records used by OpenAPI consumers.
AgencyDetailResponse = AgencyRecord
