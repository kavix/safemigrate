"""Protected administrative and SLBFE ingestion endpoints."""

from typing import Any

from fastapi import APIRouter, Depends

from carrer_agent.api.security import require_admin_key
from carrer_agent.evals.agent_runner import run_agent_evaluation
from carrer_agent.evals.runner import run_evaluation
from carrer_agent.ingestion import ingest_slbfe_all
from carrer_agent.ml.serve import reset_loaded_models
from carrer_agent.ml.train import train_models
from carrer_agent.repositories import SafeMigrateRepository


def create_admin_router(repo: SafeMigrateRepository) -> APIRouter:
    """Create router for admin stats and live SLBFE ingestion."""
    router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])

    @router.get("/stats")
    def admin_stats() -> dict[str, Any]:
        return repo.get_stats()

    @router.get("/evals")
    def admin_evals() -> dict[str, Any]:
        checkers = run_evaluation(repository=repo)
        agents = run_agent_evaluation()
        return {
            "checkers": checkers.model_dump(mode="json"),
            "agents": agents.model_dump(mode="json"),
        }

    @router.post("/ingest")
    def admin_ingest(letters: str = "A", include_vacancies: bool = True) -> dict[str, Any]:
        summary = ingest_slbfe_all(
            repository=repo,  # type: ignore[arg-type]
            letters=letters,
            include_vacancies=include_vacancies,
        )
        return summary.model_dump(mode="json")

    @router.post("/ml/train")
    def admin_train_models() -> dict[str, Any]:
        metadata = train_models()
        reset_loaded_models()
        return metadata

    return router
