"""Stdlib TF-IDF encoders and logistic regression used for local train-and-serve."""

from __future__ import annotations

import hashlib
import math
from typing import Any


def char_wb_ngrams(text: str, ngram_min: int = 3, ngram_max: int = 5) -> list[str]:
    """Return character n-grams with word-boundary padding."""
    padded = f" {(text or '').lower()} "
    grams: list[str] = []
    for size in range(ngram_min, ngram_max + 1):
        if len(padded) < size:
            continue
        grams.extend(padded[index : index + size] for index in range(len(padded) - size + 1))
    return grams


def _bucket(gram: str, dim: int) -> int:
    digest = hashlib.sha256(gram.encode("utf-8")).digest()
    return int.from_bytes(digest[:2], "big") % dim


def l2_normalize(values: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in values))
    if norm == 0:
        return values
    return [value / norm for value in values]


def _l2_normalize_sparse(values: dict[str, float]) -> dict[str, float]:
    norm = math.sqrt(sum(value * value for value in values.values()))
    if norm == 0:
        return values
    return {key: value / norm for key, value in values.items()}


class TfidfEncoder:
    """Hashed character TF-IDF encoder trained on a text corpus."""

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim
        self.idf = [1.0] * dim

    def fit(self, documents: list[str]) -> None:
        doc_freq = [0] * self.dim
        for document in documents:
            seen = {_bucket(gram, self.dim) for gram in char_wb_ngrams(document)}
            for index in seen:
                doc_freq[index] += 1
        total = max(1, len(documents))
        self.idf = [math.log((1 + total) / (1 + freq)) + 1.0 for freq in doc_freq]

    def transform(self, text: str) -> list[float]:
        counts = [0.0] * self.dim
        grams = char_wb_ngrams(text)
        if not grams:
            return counts
        for gram in grams:
            counts[_bucket(gram, self.dim)] += 1.0
        weighted = [
            (count / len(grams)) * self.idf[index] for index, count in enumerate(counts)
        ]
        return l2_normalize(weighted)

    def to_dict(self) -> dict[str, Any]:
        return {"dim": self.dim, "idf": self.idf}

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> TfidfEncoder:
        encoder = cls(dim=int(payload["dim"]))
        encoder.idf = [float(value) for value in payload["idf"]]
        return encoder


class SparseTfidfEncoder:
    """Vocabulary TF-IDF encoder used by the local classifiers."""

    def __init__(self) -> None:
        self.idf: dict[str, float] = {}

    def fit(self, documents: list[str]) -> None:
        doc_freq: dict[str, int] = {}
        for document in documents:
            for gram in set(char_wb_ngrams(document)):
                doc_freq[gram] = doc_freq.get(gram, 0) + 1
        total = max(1, len(documents))
        self.idf = {
            gram: math.log((1 + total) / (1 + freq)) + 1.0 for gram, freq in doc_freq.items()
        }

    def transform(self, text: str) -> dict[str, float]:
        grams = char_wb_ngrams(text)
        if not grams:
            return {}
        counts: dict[str, float] = {}
        for gram in grams:
            if gram in self.idf:
                counts[gram] = counts.get(gram, 0.0) + 1.0
        weighted = {
            gram: (count / len(grams)) * self.idf[gram] for gram, count in counts.items()
        }
        return _l2_normalize_sparse(weighted)

    def to_dict(self) -> dict[str, Any]:
        return {"idf": self.idf}

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> SparseTfidfEncoder:
        encoder = cls()
        encoder.idf = {str(key): float(value) for key, value in payload["idf"].items()}
        return encoder


class LogisticRegression:
    """Binary logistic regression trained with class-balanced gradient descent."""

    def __init__(self) -> None:
        self.weights: dict[str, float] = {}
        self.bias = 0.0

    def fit(
        self,
        features: list[dict[str, float]],
        labels: list[int],
        epochs: int = 350,
        learning_rate: float = 0.6,
        l2: float = 0.001,
    ) -> None:
        if not features:
            raise ValueError("Cannot train a classifier without examples.")
        vocab = sorted({key for row in features for key in row})
        self.weights = {key: 0.0 for key in vocab}
        self.bias = 0.0
        positives = max(1, sum(labels))
        negatives = max(1, len(labels) - sum(labels))
        total = len(labels)
        for _ in range(epochs):
            for vector, label in zip(features, labels, strict=True):
                probability = self.predict_proba(vector)
                class_weight = total / (2 * positives) if label == 1 else total / (2 * negatives)
                error = (probability - label) * class_weight
                self.bias -= learning_rate * error
                for key, value in vector.items():
                    current = self.weights.get(key, 0.0)
                    self.weights[key] = current - learning_rate * (error * value + l2 * current)

    def predict_proba(self, vector: dict[str, float]) -> float:
        score = self.bias + sum(self.weights.get(key, 0.0) * value for key, value in vector.items())
        clipped = max(-20.0, min(20.0, score))
        return 1.0 / (1.0 + math.exp(-clipped))

    def predict(self, vector: dict[str, float], threshold: float = 0.5) -> int:
        return 1 if self.predict_proba(vector) >= threshold else 0

    def to_dict(self) -> dict[str, Any]:
        return {"weights": self.weights, "bias": self.bias}

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> LogisticRegression:
        model = cls()
        raw_weights = payload["weights"]
        if isinstance(raw_weights, dict):
            model.weights = {str(key): float(value) for key, value in raw_weights.items()}
        else:
            model.weights = {str(index): float(value) for index, value in enumerate(raw_weights)}
        model.bias = float(payload["bias"])
        return model
