"""Local train-and-serve models for SafeMigrate classification and retrieval."""

from carrer_agent.ml.serve import (
    classify_emergency,
    classify_scam,
    embed_guidance_text,
    ensure_models_ready,
    model_status,
)

__all__ = [
    "classify_emergency",
    "classify_scam",
    "embed_guidance_text",
    "ensure_models_ready",
    "model_status",
]
