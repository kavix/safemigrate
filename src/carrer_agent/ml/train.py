"""Train local SafeMigrate classifiers and the guidance retrieval encoder."""

from __future__ import annotations

import json
import os
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from carrer_agent.ml.dataset import EMERGENCY_EXAMPLES, SCAM_EXAMPLES, LabeledExample
from carrer_agent.ml.models import LogisticRegression, SparseTfidfEncoder, TfidfEncoder

EMBEDDING_DIM = 256
_CLASSIFIER_FILE = "classifiers.json"
_RETRIEVAL_FILE = "retrieval.json"
_METADATA_FILE = "metadata.json"


def model_dir() -> Path:
    """Return the directory used to persist trained model artifacts."""
    raw = os.getenv("SAFEMIGRATE_MODEL_DIR", "").strip()
    path = Path(raw) if raw else Path(".safemigrate") / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def classifier_path() -> Path:
    return model_dir() / _CLASSIFIER_FILE


def retrieval_path() -> Path:
    return model_dir() / _RETRIEVAL_FILE


def metadata_path() -> Path:
    return model_dir() / _METADATA_FILE


def _split_examples(
    examples: list[LabeledExample],
    test_ratio: float = 0.25,
    seed: int = 42,
) -> tuple[list[LabeledExample], list[LabeledExample]]:
    rng = random.Random(seed)
    positives = [item for item in examples if item["label"] == "positive"]
    negatives = [item for item in examples if item["label"] == "negative"]
    rng.shuffle(positives)
    rng.shuffle(negatives)
    pos_holdout = max(1, int(len(positives) * test_ratio))
    neg_holdout = max(1, int(len(negatives) * test_ratio))
    test = positives[:pos_holdout] + negatives[:neg_holdout]
    train = positives[pos_holdout:] + negatives[neg_holdout:]
    return train, test


def _fit_classifier(examples: list[LabeledExample]) -> tuple[dict[str, Any], float]:
    train, test = _split_examples(examples)
    encoder = SparseTfidfEncoder()
    encoder.fit([item["text"] for item in train])
    model = LogisticRegression()
    model.fit(
        [encoder.transform(item["text"]) for item in train],
        [1 if item["label"] == "positive" else 0 for item in train],
    )
    correct = 0
    for item in test:
        predicted = model.predict(encoder.transform(item["text"]))
        expected = 1 if item["label"] == "positive" else 0
        if predicted == expected:
            correct += 1
    accuracy = correct / max(1, len(test))

    encoder.fit([item["text"] for item in examples])
    model.fit(
        [encoder.transform(item["text"]) for item in examples],
        [1 if item["label"] == "positive" else 0 for item in examples],
    )
    return {"encoder": encoder.to_dict(), "model": model.to_dict()}, accuracy


def _fit_retrieval() -> dict[str, Any]:
    from carrer_agent.tools.rag import SEED_GUIDANCE

    corpus = [
        f"{document.title} {document.text} {' '.join(document.tags)}"
        for document in SEED_GUIDANCE
    ]
    encoder = TfidfEncoder(dim=EMBEDDING_DIM)
    encoder.fit(corpus)
    return encoder.to_dict()


def train_models() -> dict[str, Any]:
    """Train classifiers and retrieval embeddings, then persist artifacts."""
    from carrer_agent.tools.rag import SEED_GUIDANCE

    emergency_model, emergency_accuracy = _fit_classifier(EMERGENCY_EXAMPLES)
    scam_model, scam_accuracy = _fit_classifier(SCAM_EXAMPLES)
    retrieval = _fit_retrieval()

    classifier_path().write_text(
        json.dumps({"emergency": emergency_model, "scam": scam_model}),
        encoding="utf-8",
    )
    retrieval_path().write_text(json.dumps(retrieval), encoding="utf-8")

    metadata = {
        "trained_at": datetime.now(UTC).isoformat(),
        "embedding_dim": EMBEDDING_DIM,
        "emergency_examples": len(EMERGENCY_EXAMPLES),
        "scam_examples": len(SCAM_EXAMPLES),
        "guidance_documents": len(SEED_GUIDANCE),
        "holdout_accuracy": {
            "emergency": round(emergency_accuracy, 4),
            "scam": round(scam_accuracy, 4),
        },
        "disclaimer": (
            "These models are advisory. Verdicts still come only from calculate_risk_score. "
            "Call SLBFE 1989 for official verification."
        ),
    }
    metadata_path().write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def cli_main() -> None:
    """CLI entry point: train local models and print artifact metadata."""
    metadata = train_models()
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    cli_main()
