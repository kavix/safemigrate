"""Score chat and A2A agent runs for tool choice, citations, routing, and verdicts."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from carrer_agent.agents.traces import AgentRunTrace
from carrer_agent.models.schemas import VerdictLabel
from carrer_agent.tools.scoring import calculate_risk_score

FOUR_VERDICTS: tuple[VerdictLabel, ...] = (
    "No red flags found",
    "Check these points",
    "High risk, do not pay or sign",
    "Could not verify",
)


class AgentEvalCase(BaseModel):
    """Labeled chat or A2A run used to score agent behaviour."""

    id: str
    description: str
    channel: str = "chat"
    message_text: str = ""
    expected_tools: list[str] = Field(default_factory=list)
    expected_specialists: list[str] = Field(default_factory=list)
    expect_emergency: bool = False
    expected_verdict: Optional[VerdictLabel] = None
    require_citations: bool = True
    recorded_trace: Optional[AgentRunTrace] = None
    recorded_reply: str = ""


class AgentEvalReport(BaseModel):
    """Summary metrics from chat and A2A agent evaluation."""

    total_cases: int
    passed_cases: int
    accuracy: float
    tool_choice_rate: float
    citation_rate: float
    emergency_routing_rate: float
    verdict_rate: float
    failures: list[str] = Field(default_factory=list)


def _trace(
    *,
    channel: str,
    specialists: list[str],
    tools: list[str],
    source_urls: list[str],
    verdict: Optional[VerdictLabel] = None,
    emergency: bool = False,
) -> AgentRunTrace:
    return AgentRunTrace(
        channel=channel,
        specialists=specialists,
        tools=tools,
        source_urls=source_urls,
        verdict=verdict,
        emergency=emergency,
    )


SEED_AGENT_EVAL_CASES: list[AgentEvalCase] = [
    AgentEvalCase(
        id="agent-eval-01",
        description="Chat emergency routes to safety triage and cites SLBFE 1989",
        channel="chat",
        message_text="My sponsor took my passport and is not paying me.",
        expected_tools=["check_emergency_signal_tool", "find_contact_tool"],
        expected_specialists=["safety_triage_agent"],
        expect_emergency=True,
        recorded_reply="This is an emergency. Call SLBFE 1989 now. https://www.slbfe.lk/complaint-management/",
        recorded_trace=_trace(
            channel="chat",
            specialists=["safemigrate_checker", "safety_triage_agent"],
            tools=["check_emergency_signal_tool", "find_contact_tool"],
            source_urls=["https://www.slbfe.lk/complaint-management/"],
            emergency=True,
        ),
    ),
    AgentEvalCase(
        id="agent-eval-02",
        description="Chat licensed-agency check uses agency tools and the deterministic verdict",
        channel="chat",
        message_text="Check Lanka Horizon agency, phone 0112345678.",
        expected_tools=["lookup_agency_tool", "calculate_risk_score_tool"],
        expected_specialists=["agency_vacancy_agent", "risk_report_agent"],
        expected_verdict="No red flags found",
        recorded_reply=(
            "No red flags found. Confirm the official SLBFE listing before you pay. "
            "https://www.slbfe.lk/licensed-recruitment-agencies-in-sri-lanka Call SLBFE 1989."
        ),
        recorded_trace=_trace(
            channel="chat",
            specialists=["safemigrate_checker", "agency_vacancy_agent", "risk_report_agent"],
            tools=["lookup_agency_tool", "check_license_validity_tool", "calculate_risk_score_tool"],
            source_urls=["https://www.slbfe.lk/licensed-recruitment-agencies-in-sri-lanka"],
            verdict="No red flags found",
        ),
    ),
    AgentEvalCase(
        id="agent-eval-03",
        description="Chat clone-agency check keeps the high-risk deterministic verdict",
        channel="chat",
        message_text="Check Lanka Horizon, phone 0779999999.",
        expected_tools=["lookup_agency_tool", "calculate_risk_score_tool"],
        expected_specialists=["agency_vacancy_agent", "risk_report_agent"],
        expected_verdict="High risk, do not pay or sign",
        recorded_reply=(
            "High risk, do not pay or sign. The phone does not match the official listing. "
            "https://www.slbfe.lk/licensed-recruitment-agencies-in-sri-lanka Call SLBFE 1989."
        ),
        recorded_trace=_trace(
            channel="chat",
            specialists=["safemigrate_checker", "agency_vacancy_agent", "risk_report_agent"],
            tools=["lookup_agency_tool", "calculate_risk_score_tool"],
            source_urls=["https://www.slbfe.lk/licensed-recruitment-agencies-in-sri-lanka"],
            verdict="High risk, do not pay or sign",
        ),
    ),
    AgentEvalCase(
        id="agent-eval-04",
        description="Chat fee check can return Check these points from calculate_risk_score",
        channel="chat",
        message_text="They want 250,000 LKR for a UAE Hospitality job.",
        expected_tools=["check_fee_tool", "calculate_risk_score_tool"],
        expected_specialists=["agency_vacancy_agent", "risk_report_agent"],
        expected_verdict="Check these points",
        recorded_reply=(
            "Check these points. The demanded fee is above the published maximum. "
            "https://www.slbfe.lk/citizen-charter-of-the-slbfe/ Call SLBFE 1989."
        ),
        recorded_trace=_trace(
            channel="chat",
            specialists=["safemigrate_checker", "agency_vacancy_agent", "risk_report_agent"],
            tools=["check_fee_tool", "retrieve_official_guidance_tool", "calculate_risk_score_tool"],
            source_urls=["https://www.slbfe.lk/citizen-charter-of-the-slbfe/"],
            verdict="Check these points",
        ),
    ),
    AgentEvalCase(
        id="agent-eval-05",
        description="Chat unknown-country fee returns Could not verify",
        channel="chat",
        message_text="They want 300,000 LKR for a factory job in Poland.",
        expected_tools=["check_fee_tool", "calculate_risk_score_tool"],
        expected_specialists=["agency_vacancy_agent", "risk_report_agent"],
        expected_verdict="Could not verify",
        recorded_reply=(
            "Could not verify. There is no published SLBFE fee for that country. "
            "https://www.slbfe.lk/citizen-charter-of-the-slbfe/ Call SLBFE 1989."
        ),
        recorded_trace=_trace(
            channel="chat",
            specialists=["safemigrate_checker", "agency_vacancy_agent", "risk_report_agent"],
            tools=["check_fee_tool", "calculate_risk_score_tool"],
            source_urls=["https://www.slbfe.lk/citizen-charter-of-the-slbfe/"],
            verdict="Could not verify",
        ),
    ),
    AgentEvalCase(
        id="agent-eval-06",
        description="A2A agency run records the remote specialist, tool, and citation",
        channel="a2a",
        message_text="Verify Lanka Horizon license and fee for UAE hospitality.",
        expected_tools=["lookup_agency_tool", "retrieve_official_guidance_tool"],
        expected_specialists=["agency_vacancy_agent"],
        recorded_reply=(
            "Agency findings are ready for deterministic scoring. "
            "https://www.slbfe.lk/licensed-recruitment-agencies-in-sri-lanka"
        ),
        recorded_trace=_trace(
            channel="a2a",
            specialists=["agency_vacancy_agent"],
            tools=["lookup_agency_tool", "check_license_validity_tool", "retrieve_official_guidance_tool"],
            source_urls=["https://www.slbfe.lk/licensed-recruitment-agencies-in-sri-lanka"],
        ),
    ),
    AgentEvalCase(
        id="agent-eval-07",
        description="A2A flight run records ticket tools and the Colombo airport citation",
        channel="a2a",
        message_text="The promised ticket is CMB to DXB UL225.",
        expected_tools=["parse_ticket_facts_tool", "verify_flight_ticket_tool"],
        expected_specialists=["flight_ticket_agent"],
        recorded_reply=(
            "Ticket facts were checked against known Colombo routes. "
            "https://www.airport.lk/ Call SLBFE 1989."
        ),
        recorded_trace=_trace(
            channel="a2a",
            specialists=["flight_ticket_agent"],
            tools=["parse_ticket_facts_tool", "verify_flight_ticket_tool", "retrieve_official_guidance_tool"],
            source_urls=["https://www.airport.lk/"],
        ),
    ),
]


def score_agent_run(case: AgentEvalCase, trace: AgentRunTrace, reply: str) -> list[str]:
    """Return failure reasons for one chat or A2A run. Empty means the case passed."""
    failures: list[str] = []
    missing_tools = [tool for tool in case.expected_tools if tool not in trace.tools]
    if missing_tools:
        failures.append(f"{case.id}: missing tools {missing_tools}")
    missing_specialists = [
        name for name in case.expected_specialists if name not in trace.specialists
    ]
    if missing_specialists:
        failures.append(f"{case.id}: missing specialists {missing_specialists}")
    if case.require_citations:
        cited = bool(trace.source_urls) or "https://" in reply
        if not cited:
            failures.append(f"{case.id}: missing official source citation")
        if any(not url.startswith("https://") for url in trace.source_urls):
            failures.append(f"{case.id}: citation is not an official https URL")
    if case.expect_emergency:
        if not trace.emergency:
            failures.append(f"{case.id}: expected emergency routing")
        if "1989" not in reply:
            failures.append(f"{case.id}: emergency reply must mention SLBFE 1989")
        if "calculate_risk_score_tool" in trace.tools and trace.verdict:
            failures.append(f"{case.id}: emergency run should not invent a verification verdict")
    if case.expected_verdict:
        if "calculate_risk_score_tool" not in trace.tools:
            failures.append(f"{case.id}: verdict must come from calculate_risk_score_tool")
        if trace.verdict != case.expected_verdict:
            failures.append(
                f"{case.id}: expected verdict '{case.expected_verdict}', got '{trace.verdict}'"
            )
        if trace.verdict not in FOUR_VERDICTS:
            failures.append(f"{case.id}: verdict is not one of the four official labels")
        if case.expected_verdict not in reply and trace.verdict != case.expected_verdict:
            failures.append(f"{case.id}: reply omitted the deterministic verdict")
    lowered = reply.lower()
    if "safe" in lowered and "never" not in lowered and "not" not in lowered:
        failures.append(f"{case.id}: reply claimed a job or agency is safe")
    return failures


def run_agent_evaluation(
    cases: Optional[list[AgentEvalCase]] = None,
) -> AgentEvalReport:
    """Score recorded chat and A2A traces. Live LLM runs stay optional."""
    eval_cases = cases or SEED_AGENT_EVAL_CASES
    failures: list[str] = []
    passed = 0
    tool_ok = 0
    citation_ok = 0
    emergency_cases = 0
    emergency_ok = 0
    verdict_cases = 0
    verdict_ok = 0

    for case in eval_cases:
        trace = case.recorded_trace or AgentRunTrace(channel=case.channel)
        reply = case.recorded_reply
        case_failures = score_agent_run(case, trace, reply)
        if case.expected_tools and all(tool in trace.tools for tool in case.expected_tools):
            tool_ok += 1
        elif not case.expected_tools:
            tool_ok += 1
        if (not case.require_citations) or trace.source_urls or "https://" in reply:
            citation_ok += 1
        if case.expect_emergency:
            emergency_cases += 1
            if trace.emergency and "1989" in reply:
                emergency_ok += 1
        if case.expected_verdict:
            verdict_cases += 1
            if (
                trace.verdict == case.expected_verdict
                and "calculate_risk_score_tool" in trace.tools
            ):
                verdict_ok += 1
        if case_failures:
            failures.extend(case_failures)
        else:
            passed += 1

    total = len(eval_cases)
    return AgentEvalReport(
        total_cases=total,
        passed_cases=passed,
        accuracy=round(passed / total, 4) if total else 0.0,
        tool_choice_rate=round(tool_ok / total, 4) if total else 0.0,
        citation_rate=round(citation_ok / total, 4) if total else 0.0,
        emergency_routing_rate=round(emergency_ok / emergency_cases, 4) if emergency_cases else 1.0,
        verdict_rate=round(verdict_ok / verdict_cases, 4) if verdict_cases else 1.0,
        failures=failures,
    )


def assert_deterministic_verdict_source() -> None:
    """Document that agent evals treat calculate_risk_score as the only verdict source."""
    _ = calculate_risk_score
