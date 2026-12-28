"""Public ThunderID status for the worker UI."""

from fastapi import APIRouter

from carrer_agent.api.schemas import IdentityAgentsResponse, IdentityStatusResponse
from carrer_agent.identity.thunderid import agent_identity_status, identity_status


def create_identity_router() -> APIRouter:
    """Create a public identity status router."""
    router = APIRouter()

    @router.get("/identity/status", response_model=IdentityStatusResponse)
    def get_identity_status() -> IdentityStatusResponse:
        return IdentityStatusResponse.model_validate(identity_status())

    @router.get("/identity/agents", response_model=IdentityAgentsResponse)
    def get_identity_agents() -> IdentityAgentsResponse:
        return IdentityAgentsResponse.model_validate(agent_identity_status())

    return router
