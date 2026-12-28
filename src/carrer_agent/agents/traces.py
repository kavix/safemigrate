"""Collect privacy-safe agent traces from ADK chat and A2A events."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from carrer_agent.models.schemas import VerdictLabel
from carrer_agent.repositories.seed_data import SLBFE_COMPLAINT_SOURCE

SPECIALIST_NAMES = {
    "safemigrate_checker",
    "safety_triage_agent",
    "agency_vacancy_agent",
    "flight_ticket_agent",
    "contract_forensics_agent",
    "cross_validator_agent",
    "risk_report_agent",
}

_VERDICTS: set[str] = {
    "No red flags found",
    "Check these points",
    "High risk, do not pay or sign",
    "Could not verify",
}


class AgentTraceStep(BaseModel):
    """One specialist, tool, or citation observed during a chat or A2A run."""

    specialist: str
    tool: Optional[str] = None
    source_urls: list[str] = Field(default_factory=list)
    kind: str = "specialist"


class AgentRunTrace(BaseModel):
    """Privacy-safe trace of one coordinator or A2A run."""

    specialists: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)
    steps: list[AgentTraceStep] = Field(default_factory=list)
    verdict: Optional[VerdictLabel] = None
    emergency: bool = False
    channel: str = "chat"


def _as_dict(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def collect_source_urls(payload: Any) -> list[str]:
    """Return official https source URLs found in a tool payload."""
    found: list[str] = []

    def walk(value: Any) -> None:
        value = _as_dict(value)
        if isinstance(value, dict):
            for key, nested in value.items():
                if key in {"source_url", "url"} and isinstance(nested, str) and nested.startswith("https://"):
                    if nested not in found:
                        found.append(nested)
                else:
                    walk(nested)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(payload)
    return found


def _function_name(item: Any) -> str:
    return str(getattr(item, "name", "") or "")


def _function_response_payload(item: Any) -> Any:
    response = getattr(item, "response", None)
    if response is None:
        return {}
    return _as_dict(response)


def _transfer_target(call: Any) -> Optional[str]:
    args = getattr(call, "args", None) or {}
    if isinstance(args, dict):
        target = args.get("agent_name") or args.get("agent")
        if isinstance(target, str) and target:
            return target
    return None


def record_event(trace: AgentRunTrace, event: Any) -> AgentRunTrace:
    """Append specialist, tool, citation, emergency, and verdict facts from one ADK event."""
    author = str(getattr(event, "author", "") or "safemigrate_checker")
    if author not in trace.specialists:
        trace.specialists.append(author)
        trace.steps.append(AgentTraceStep(specialist=author, kind="specialist"))

    for call in event.get_function_calls() if hasattr(event, "get_function_calls") else []:
        name = _function_name(call)
        if not name:
            continue
        target = _transfer_target(call) if name == "transfer_to_agent" else None
        specialist = target or author
        if specialist not in trace.specialists:
            trace.specialists.append(specialist)
        if name not in trace.tools:
            trace.tools.append(name)
        trace.steps.append(AgentTraceStep(specialist=specialist, tool=name, kind="tool_call"))

    for response in event.get_function_responses() if hasattr(event, "get_function_responses") else []:
        name = _function_name(response)
        payload = _function_response_payload(response)
        urls = collect_source_urls(payload)
        for url in urls:
            if url not in trace.source_urls:
                trace.source_urls.append(url)
        if name and name not in trace.tools:
            trace.tools.append(name)
        if name == "check_emergency_signal_tool" and isinstance(payload, dict):
            trace.emergency = bool(payload.get("is_emergency"))
        if name == "find_contact_tool" and SLBFE_COMPLAINT_SOURCE not in trace.source_urls:
            # Official contacts always escalate to SLBFE 1989.
            if any(
                isinstance(contact, dict) and str(contact.get("phone")) == "1989"
                for contact in (payload.get("contacts") or [])
            ):
                trace.source_urls.append(SLBFE_COMPLAINT_SOURCE)
                urls = [*urls, SLBFE_COMPLAINT_SOURCE]
        if name == "calculate_risk_score_tool" and isinstance(payload, dict):
            verdict = payload.get("verdict")
            if verdict in _VERDICTS:
                trace.verdict = verdict  # type: ignore[assignment]
        trace.steps.append(
            AgentTraceStep(
                specialist=author,
                tool=name or None,
                source_urls=urls,
                kind="tool_result",
            )
        )
    return trace


def empty_trace(channel: str = "chat") -> AgentRunTrace:
    """Return an empty trace for a chat or A2A run."""
    return AgentRunTrace(channel=channel)
