"""Train-and-serve tests for local classifiers and TF-IDF retrieval."""

from pathlib import Path

from fastapi.testclient import TestClient

from carrer_agent.api.app import create_app
from carrer_agent.ml.serve import (
    classify_emergency,
    classify_scam,
    embed_guidance_text,
    model_status,
    reset_loaded_models,
)
from carrer_agent.ml.train import train_models
from carrer_agent.repositories.sql_repository import SqlSafeMigrateRepository
from carrer_agent.tools.ml_signals import detect_emergency_with_ml, ml_scam_findings
from carrer_agent.tools.rag import retrieve_guidance
from carrer_agent.tools.scoring import calculate_risk_score


def _prepare_models(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("SAFEMIGRATE_MODEL_DIR", str(tmp_path / "models"))
    reset_loaded_models()
    train_models()
    reset_loaded_models()


def test_train_models_writes_artifacts_and_status(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _prepare_models(tmp_path, monkeypatch)
    status = model_status()
    assert status.ready is True
    assert status.embedding_dim == 256
    assert (tmp_path / "models" / "classifiers.json").is_file()
    assert (tmp_path / "models" / "retrieval.json").is_file()
    dumped = str(status.model_dump())
    assert "passport number" not in dumped.lower()


def test_classifier_flags_scam_and_emergency_paraphrase(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _prepare_models(tmp_path, monkeypatch)
    scam = classify_scam("Please send the fee first by eZ Cash to a personal wallet.")
    emergency = classify_emergency("They confiscated my passport and locked me in.")
    normal = classify_scam("Please check this licensed agency and SLBFE license number.")
    assert scam.label == "positive"
    assert emergency.label == "positive"
    assert normal.label == "negative"


def test_ml_findings_do_not_invent_a_verdict(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _prepare_models(tmp_path, monkeypatch)
    findings = ml_scam_findings("Pay first today through eZ Cash to a personal account.")
    assert findings
    verdict = calculate_risk_score(findings)
    assert verdict.verdict in {
        "No red flags found",
        "Check these points",
        "High risk, do not pay or sign",
        "Could not verify",
    }
    assert all(finding.source_url.startswith("https://") for finding in findings)


def test_emergency_wrapper_keeps_normal_checks_out_of_help_mode(
    tmp_path: Path, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    _prepare_models(tmp_path, monkeypatch)
    result = detect_emergency_with_ml("Please check Lanka Horizon agency in Colombo.")
    assert result.is_emergency is False


def test_trained_retrieval_cites_official_sources(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _prepare_models(tmp_path, monkeypatch)
    vector = embed_guidance_text("agency asked me to hand over my passport")
    assert len(vector) == 256
    hits = retrieve_guidance("agency asked me to hand over my passport")
    assert hits
    assert any("passport" in hit.text.lower() for hit in hits)
    assert all(hit.source_url.startswith("https://") for hit in hits)


def test_ml_http_train_and_serve(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _prepare_models(tmp_path, monkeypatch)
    repo = SqlSafeMigrateRepository(database_url=f"sqlite:///{tmp_path / 'ml.db'}")
    repo.create_tables()
    repo.seed_if_empty()
    client = TestClient(create_app(repository=repo, mount_a2a=False))

    status = client.get("/ml/status")
    assert status.status_code == 200
    assert status.json()["ready"] is True
    assert "1989" in status.json()["disclaimer"]

    classified = client.post(
        "/ml/classify",
        json={"text": "Guaranteed visa, no experience needed, pay immediately."},
    )
    assert classified.status_code == 200
    body = classified.json()
    assert body["scam"]["label"] == "positive"
    assert "verdict" not in body

    trained = client.post("/admin/ml/train")
    assert trained.status_code == 200
    assert trained.json()["embedding_dim"] == 256
