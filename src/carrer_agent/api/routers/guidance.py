"""Official guidance retrieval. Verdicts still come from deterministic scoring."""

from fastapi import APIRouter, Depends

from carrer_agent.api.schemas import GuidanceSearchRequest
from carrer_agent.api.security import require_verify_read
from carrer_agent.tools.rag import guidance_backend_name, retrieve_guidance


def create_guidance_router() -> APIRouter:
    """Create router for official SLBFE guidance retrieval."""
    router = APIRouter()
    verify_dep = Depends(require_verify_read())

    @router.post("/guidance/search", dependencies=[verify_dep])
    def search_guidance(req: GuidanceSearchRequest) -> dict:
        hits = retrieve_guidance(req.query, limit=req.limit)
        return {
            "backend": guidance_backend_name(),
            "hits": [hit.model_dump(mode="json") for hit in hits],
            "disclaimer": "SafeMigrate never declares a job or agency safe. Call SLBFE 1989.",
        }

    return router
