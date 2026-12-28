"""Retrieve official SafeMigrate guidance with trained TF-IDF embeddings and optional pgvector."""

from __future__ import annotations

import os
from typing import Optional

from pydantic import BaseModel, Field

from carrer_agent.ml.serve import (
    cosine_similarity,
    embed_guidance_text,
    hashed_fallback_embedding,
)
from carrer_agent.ml.train import EMBEDDING_DIM
from carrer_agent.repositories.seed_data import (
    CMB_AIRPORT_SOURCE,
    SLBFE_AGENCY_SOURCE,
    SLBFE_CHARTER_SOURCE,
    SLBFE_COMPLAINT_SOURCE,
)

_LOCAL_BACKEND = "local-tfidf"


class GuidanceDocument(BaseModel):
    """One official guidance chunk used as a retrieval fact source."""

    id: str
    title: str
    text: str
    source_url: str
    language: str = "en"
    tags: list[str] = Field(default_factory=list)


class GuidanceHit(BaseModel):
    """A retrieved official guidance chunk with similarity score."""

    id: str
    title: str
    text: str
    source_url: str
    score: float
    backend: str


SEED_GUIDANCE: list[GuidanceDocument] = [
    GuidanceDocument(
        id="guide-agency-license",
        title="Check the agency license before you pay",
        text=(
            "A Sri Lankan foreign employment agency must appear on the SLBFE licensed agency list. "
            "Match the official name, license number, phone, and address. A matching name with a "
            "different phone can be a clone agency. Suspended, cancelled, or expired licenses are high risk."
        ),
        source_url=SLBFE_AGENCY_SOURCE,
        tags=["agency", "license", "clone"],
    ),
    GuidanceDocument(
        id="guide-fees",
        title="Recruitment fees have a published maximum",
        text=(
            "Compare any demanded recruitment fee in LKR with the published SLBFE maximum for the "
            "destination country and job category. Paying through a personal bank account, eZ Cash, "
            "or mCash is a warning sign. Call SLBFE 1989 before you pay."
        ),
        source_url=SLBFE_CHARTER_SOURCE,
        tags=["fee", "payment", "ez cash"],
    ),
    GuidanceDocument(
        id="guide-passport",
        title="Do not hand over your passport",
        text=(
            "An employer or agency should not keep your original passport. A request to hand over "
            "the passport before verified approval is a critical warning. If your passport is held "
            "abroad, contact SLBFE 1989, the embassy labour section, and police or CID."
        ),
        source_url=SLBFE_COMPLAINT_SOURCE,
        tags=["passport", "emergency", "1989"],
    ),
    GuidanceDocument(
        id="guide-contract",
        title="Read salary, hours, and deductions in the contract",
        text=(
            "Check monthly salary, working hours, housing, return ticket, and any salary deductions. "
            "A passport-retention clause or illegal deduction is high risk. If the advertisement and "
            "contract disagree on job title or salary, stop and confirm with SLBFE 1989."
        ),
        source_url=SLBFE_CHARTER_SOURCE,
        tags=["contract", "salary", "hours"],
    ),
    GuidanceDocument(
        id="guide-ticket",
        title="Confirm the promised Colombo flight and return ticket",
        text=(
            "Promised migrant-worker flights usually leave from Colombo CMB. Confirm the destination "
            "city, departure date, and whether a return ticket was promised. An extra ticket fee, a "
            "dummy ticket, or a one-way ticket after a return promise needs official confirmation."
        ),
        source_url=CMB_AIRPORT_SOURCE,
        tags=["ticket", "flight", "cmb", "return"],
    ),
    GuidanceDocument(
        id="guide-booking",
        title="Book travel only after the job and agency check",
        text=(
            "Search Colombo departures only after the agency, fee, and job offer have been checked. "
            "Keep the booking reference. Do not send passport numbers, NIC numbers, or card details "
            "through chat. Pay the published fare through the licensed agency or an official bank transfer."
        ),
        source_url=SLBFE_COMPLAINT_SOURCE,
        tags=["booking", "payment", "flight"],
    ),
    GuidanceDocument(
        id="guide-help",
        title="Use SLBFE 1989 for official help",
        text=(
            "SafeMigrate never declares a job or agency safe. Official verification and complaints "
            "go through the Sri Lanka Bureau of Foreign Employment. Call the 24-hour hotline 1989 "
            "before you pay, sign, or travel."
        ),
        source_url=SLBFE_COMPLAINT_SOURCE,
        tags=["1989", "help", "complaint"],
    ),
]


def embed_text(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Embed text with the trained retrieval model, falling back to hashed vectors."""
    try:
        vector = embed_guidance_text(text)
        if len(vector) == dim:
            return vector
    except Exception:
        pass
    return hashed_fallback_embedding(text, dim=dim)


def cosine_similarity_safe(left: list[float], right: list[float]) -> float:
    """Return cosine similarity for two equal-length vectors."""
    if len(left) != len(right):
        return 0.0
    return cosine_similarity(left, right)


_ACTIVE_BACKEND = _LOCAL_BACKEND


def _pgvector_enabled() -> bool:
    url = os.getenv("SAFEMIGRATE_DATABASE_URL", "")
    flag = os.getenv("SAFEMIGRATE_PGVECTOR", "").strip().lower()
    if not url.startswith("postgresql"):
        return False
    if flag in {"0", "false", "no"}:
        return False
    return True


def _vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def _retrieve_pgvector(query: str, limit: int) -> Optional[list[GuidanceHit]]:
    """Query official guidance from pgvector when Postgres is available."""
    if not _pgvector_enabled():
        return None
    url = os.getenv("SAFEMIGRATE_DATABASE_URL", "")
    try:
        import psycopg
    except ImportError:
        return None
    try:
        query_vec = _vector_literal(embed_text(query))
        with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://")) as conn:
            rows = conn.execute(
                """
                SELECT id, title, body, source_url,
                       1 - (embedding <=> %s::vector) AS score
                FROM guidance_chunks
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (query_vec, query_vec, max(1, limit)),
            ).fetchall()
        hits = [
            GuidanceHit(
                id=str(row[0]),
                title=str(row[1]),
                text=str(row[2]),
                source_url=str(row[3]),
                score=round(float(row[4] or 0), 4),
                backend="pgvector",
            )
            for row in rows
            if float(row[4] or 0) > 0 and str(row[3]).startswith("https://")
        ]
        global _ACTIVE_BACKEND
        _ACTIVE_BACKEND = "pgvector"
        return hits
    except Exception:
        return None


def retrieve_guidance(query: str, limit: int = 3) -> list[GuidanceHit]:
    """Return the closest official guidance chunks for a worker question."""
    cleaned = (query or "").strip()
    if not cleaned:
        return []
    pg_hits = _retrieve_pgvector(cleaned, limit)
    if pg_hits is not None:
        return pg_hits
    global _ACTIVE_BACKEND
    _ACTIVE_BACKEND = _LOCAL_BACKEND
    query_vec = embed_text(cleaned)
    scored: list[GuidanceHit] = []
    for document in SEED_GUIDANCE:
        score = cosine_similarity_safe(
            query_vec,
            embed_text(f"{document.title} {document.text} {' '.join(document.tags)}"),
        )
        scored.append(
            GuidanceHit(
                id=document.id,
                title=document.title,
                text=document.text,
                source_url=document.source_url,
                score=round(score, 4),
                backend=_LOCAL_BACKEND,
            )
        )
    scored.sort(key=lambda item: item.score, reverse=True)
    return [
        hit
        for hit in scored[: max(1, limit)]
        if hit.score > 0 and hit.source_url.startswith("https://")
    ]


def guidance_backend_name() -> str:
    """Return the active retrieval backend name."""
    if _pgvector_enabled() and _ACTIVE_BACKEND == "pgvector":
        return "pgvector"
    if _pgvector_enabled():
        return "pgvector" if try_enable_pgvector() else _LOCAL_BACKEND
    return _LOCAL_BACKEND


def try_enable_pgvector(database_url: Optional[str] = None) -> bool:
    """Create the pgvector extension and guidance table when Postgres is available."""
    url = database_url or os.getenv("SAFEMIGRATE_DATABASE_URL", "")
    if not url.startswith("postgresql"):
        return False
    try:
        import psycopg
    except ImportError:
        return False
    try:
        with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://")) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            current_dim = conn.execute(
                """
                SELECT atttypmod
                FROM pg_attribute
                JOIN pg_class ON pg_class.oid = pg_attribute.attrelid
                WHERE pg_class.relname = 'guidance_chunks'
                  AND pg_attribute.attname = 'embedding'
                """
            ).fetchone()
            if current_dim and int(current_dim[0]) not in {EMBEDDING_DIM, -1}:
                conn.execute("DROP TABLE IF EXISTS guidance_chunks")
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS guidance_chunks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    embedding vector({EMBEDDING_DIM})
                )
                """
            )
            for document in SEED_GUIDANCE:
                embedding = embed_text(f"{document.title} {document.text} {' '.join(document.tags)}")
                conn.execute(
                    """
                    INSERT INTO guidance_chunks (id, title, body, source_url, embedding)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        title = EXCLUDED.title,
                        body = EXCLUDED.body,
                        source_url = EXCLUDED.source_url,
                        embedding = EXCLUDED.embedding
                    """,
                    (document.id, document.title, document.text, document.source_url, embedding),
                )
            conn.commit()
        os.environ["SAFEMIGRATE_PGVECTOR"] = "true"
        global _ACTIVE_BACKEND
        _ACTIVE_BACKEND = "pgvector"
        return True
    except Exception:
        return False
