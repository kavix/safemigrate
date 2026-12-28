"""Train-and-serve endpoints for local advisory classifiers."""

from fastapi import APIRouter, Depends

from carrer_agent.api.schemas import MlClassifyRequest, MlClassifyResponse, MlStatusResponse
from carrer_agent.api.security import require_verify_read
from carrer_agent.ml.serve import classify_emergency, classify_scam, model_status


def create_ml_router() -> APIRouter:
    """Create router for local ML classification. Verdicts stay deterministic."""
    router = APIRouter()
    verify_dep = Depends(require_verify_read())

    @router.get("/ml/status", response_model=MlStatusResponse)
    def ml_status() -> MlStatusResponse:
        status = model_status()
        return MlStatusResponse(
            ready=status.ready,
            embedding_dim=status.embedding_dim,
            trained_at=status.trained_at,
            holdout_accuracy=status.holdout_accuracy,
            artifacts=status.artifacts,
            disclaimer=(
                "Local models are advisory. Verdicts come only from calculate_risk_score. "
                "Call SLBFE 1989."
            ),
        )

    @router.post("/ml/classify", response_model=MlClassifyResponse, dependencies=[verify_dep])
    def ml_classify(req: MlClassifyRequest) -> MlClassifyResponse:
        emergency = classify_emergency(req.text)
        scam = classify_scam(req.text)
        return MlClassifyResponse(
            emergency=emergency.model_dump(mode="json"),
            scam=scam.model_dump(mode="json"),
            disclaimer=(
                "These labels do not declare a job safe. Official checks and scoring stay "
                "deterministic. Call SLBFE 1989."
            ),
        )

    return router
