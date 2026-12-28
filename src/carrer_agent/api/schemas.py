"""HTTP request and response schemas for the SafeMigrate FastAPI gateway."""

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field

from carrer_agent.agents.traces import AgentTraceStep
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
    VerdictLabel,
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


class WorkerPermissionMap(BaseModel):
    chat: str = "agent:access"
    checks: str = "verify:read"
    booking: str = "verify:read"
    guidance: str = "verify:read"


class IdentityStatusResponse(BaseModel):
    enabled: bool
    reachable: bool
    protects_checks: bool
    protects_chat: bool
    protects_booking: bool
    protects_guidance: bool
    worker_login_required: bool
    worker_permissions: WorkerPermissionMap = Field(default_factory=WorkerPermissionMap)


class IdentityAgentResponse(BaseModel):
    name: str
    role: Literal["coordinator", "agency", "flight", "telegram", "api"]
    credentials_configured: bool
    a2a_url: Optional[str] = None
    card_public: Optional[bool] = None
    tasks_require_token: Optional[bool] = None


class IdentityAgentsResponse(BaseModel):
    enabled: bool
    reachable: bool
    agents: list[IdentityAgentResponse]


class FlightSearchRequest(BaseModel):
    destination_airport: str
    departure_date: str
    passengers: int = Field(default=1, ge=1, le=9)


class FlightHoldRequest(BaseModel):
    offer_id: str
    passengers: int = Field(default=1, ge=1, le=9)


class FlightPayRequest(BaseModel):
    booking_id: str
    payment_method: Literal["agency_counter", "bank_transfer"]


class GuidanceSearchRequest(BaseModel):
    query: str
    limit: int = Field(default=3, ge=1, le=5)


class MlClassifyRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class MlClassifyResponse(BaseModel):
    emergency: dict
    scam: dict
    disclaimer: str


class MlStatusResponse(BaseModel):
    ready: bool
    embedding_dim: int
    trained_at: Optional[str] = None
    holdout_accuracy: dict[str, float] = Field(default_factory=dict)
    artifacts: dict[str, bool] = Field(default_factory=dict)
    disclaimer: str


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
    traces: list[AgentTraceStep] = Field(default_factory=list)
    specialists: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)
    verdict: Optional[VerdictLabel] = None
    emergency: bool = False


# Re-export domain records used by OpenAPI consumers.
AgencyDetailResponse = AgencyRecord
