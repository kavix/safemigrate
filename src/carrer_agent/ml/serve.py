"""Load trained SafeMigrate models and serve classification or embeddings."""

from __future__ import annotations

import json
import threading
from typing import Any, Optional

from pydantic import BaseModel, Field

from carrer_agent.ml.models import (
    LogisticRegression,
    SparseTfidfEncoder,
    TfidfEncoder,
    l2_normalize,
)
from carrer_agent.ml.train import (
    EMBEDDING_DIM,
    classifier_path,
    metadata_path,
    retrieval_path,
    train_models,
)

_LOCK = threading.RLock()
_MODELS: dict[str, Any] = {}


class ClassificationResult(BaseModel):
    """Advisory classifier output. This never sets a SafeMigrate verdict."""

    task: str
    label: str
    probability: float
    used_model: bool = True
    model_name: str = "tfidf-logreg"


class ModelStatus(BaseModel):
    """Public train-and-serve status with no secrets and no worker text."""

    ready: bool
    embedding_dim: int = EMBEDDING_DIM
    trained_at: Optional[str] = None
    holdout_accuracy: dict[str, float] = Field(default_factory=dict)
    artifacts: dict[str, bool] = Field(default_factory=dict)


def _artifacts_present() -> bool:
    return classifier_path().is_file() and retrieval_path().is_file()


def ensure_models_ready() -> None:
    """Train models if artifacts are missing, then load them into memory."""
    with _LOCK:
        if _MODELS.get("loaded"):
            return
        if not _artifacts_present():
            train_models()
        classifiers = json.loads(classifier_path().read_text(encoding="utf-8"))
        loaded: dict[str, Any] = {}
        for task, payload in classifiers.items():
            loaded[task] = {
                "encoder": SparseTfidfEncoder.from_dict(payload["encoder"]),
                "model": LogisticRegression.from_dict(payload["model"]),
            }
        _MODELS["classifiers"] = loaded
        _MODELS["retrieval"] = TfidfEncoder.from_dict(
            json.loads(retrieval_path().read_text(encoding="utf-8"))
        )
        if metadata_path().is_file():
            _MODELS["metadata"] = json.loads(metadata_path().read_text(encoding="utf-8"))
        else:
            _MODELS["metadata"] = {}
        _MODELS["loaded"] = True


def reset_loaded_models() -> None:
    """Clear in-memory models. Used by tests after retraining."""
    with _LOCK:
        _MODELS.clear()


def model_status() -> ModelStatus:
    """Return whether trained artifacts are available."""
    try:
        ensure_models_ready()
    except Exception:
        return ModelStatus(
            ready=False,
            artifacts={
                "classifiers": classifier_path().is_file(),
                "retrieval": retrieval_path().is_file(),
            },
        )
    metadata = _MODELS.get("metadata") or {}
    return ModelStatus(
        ready=True,
        embedding_dim=int(metadata.get("embedding_dim") or EMBEDDING_DIM),
        trained_at=metadata.get("trained_at"),
        holdout_accuracy=dict(metadata.get("holdout_accuracy") or {}),
        artifacts={"classifiers": True, "retrieval": True},
    )


def classify_text(task: str, text: str, threshold: float = 0.80) -> ClassificationResult:
    """Classify worker or ad text with a trained local model."""
    cleaned = (text or "").strip()
    if not cleaned:
        return ClassificationResult(
            task=task,
            label="negative",
            probability=0.0,
            used_model=False,
        )
    ensure_models_ready()
    bundle = _MODELS["classifiers"][task]
    probability = bundle["model"].predict_proba(bundle["encoder"].transform(cleaned))
    return ClassificationResult(
        task=task,
        label="positive" if probability >= threshold else "negative",
        probability=round(probability, 4),
    )


def classify_emergency(text: str, threshold: float = 0.80) -> ClassificationResult:
    """Advisory emergency classification for paraphrased distress messages."""
    return classify_text("emergency", text, threshold=threshold)


def classify_scam(text: str, threshold: float = 0.80) -> ClassificationResult:
    """Advisory scam classification for untrusted ads or chat text."""
    return classify_text("scam", text, threshold=threshold)


def embed_guidance_text(text: str) -> list[float]:
    """Return a dense TF-IDF embedding for official-guidance retrieval."""
    ensure_models_ready()
    encoder: TfidfEncoder = _MODELS["retrieval"]
    return encoder.transform(text or "")


def hashed_fallback_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic hashed embedding used only if trained retrieval is unavailable."""
    import hashlib
    import re

    token_re = re.compile(r"\w+", flags=re.UNICODE)
    vector = [0.0] * dim
    for token in token_re.findall((text or "").lower()):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:2], "big") % dim
        vector[index] += 1.0
    return l2_normalize(vector)


def cosine_similarity(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))
