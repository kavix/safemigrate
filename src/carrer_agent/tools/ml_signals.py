"""Advisory ML findings that never set a SafeMigrate verdict."""

from __future__ import annotations

from carrer_agent.ml.serve import classify_emergency, classify_scam
from carrer_agent.models.schemas import EmergencyCheckResult, Finding, LanguageCode
from carrer_agent.tools.safety import detect_emergency_signal

_SLBFE_COMPLAINT = "https://www.slbfe.lk/complaint-management/"


def detect_emergency_with_ml(
    text: str,
    language: LanguageCode = "en",
    threshold: float = 0.80,
) -> EmergencyCheckResult:
    """Combine keyword emergency rules with the trained local classifier."""
    keyword_res = detect_emergency_signal(text, language=language)
    if keyword_res.is_emergency:
        return keyword_res

    prediction = classify_emergency(text, threshold=threshold)
    if prediction.label != "positive":
        return keyword_res

    return EmergencyCheckResult(
        is_emergency=True,
        situation_type="abroad_distress",
        matched_signals=[f"ml_emergency:{prediction.probability:.2f}"],
    )


def ml_scam_findings(
    text: str,
    existing: list[Finding] | None = None,
    threshold: float = 0.80,
) -> list[Finding]:
    """Return an advisory scam finding when the trained model is confident.

    Keyword or Jev findings already covering scam cues skip the extra ML
    finding so scores are not double-counted.
    """
    if existing:
        return []
    prediction = classify_scam(text, threshold=threshold)
    if prediction.label != "positive":
        return []
    return [
        Finding(
            checker="ml_classifier",
            label="ml_scam_signal",
            severity="warning",
            points=20,
            evidence_text=(
                "Local trained classifier flagged scam-like recruitment language "
                f"(confidence: {prediction.probability:.0%}). Confirm with SLBFE 1989."
            ),
            source_url=_SLBFE_COMPLAINT,
        )
    ]
