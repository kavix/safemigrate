"""Agent traces, chat/A2A evaluation, and deterministic verdict sourcing."""

from types import SimpleNamespace

from carrer_agent.agents.traces import collect_source_urls, empty_trace, record_event
from carrer_agent.evals.agent_runner import (
    SEED_AGENT_EVAL_CASES,
    run_agent_evaluation,
    score_agent_run,
)
from carrer_agent.tools.adk_tools import calculate_risk_score_tool, lookup_agency_tool


def test_agent_evaluation_scores_chat_and_a2a_seed_runs() -> None:
    report = run_agent_evaluation()
    assert report.passed_cases == report.total_cases
    assert report.accuracy == 1.0
    assert report.tool_choice_rate == 1.0
    assert report.citation_rate == 1.0
    assert report.emergency_routing_rate == 1.0
    assert report.verdict_rate == 1.0
    channels = {case.channel for case in SEED_AGENT_EVAL_CASES}
    assert channels == {"chat", "a2a"}
    verdicts = {case.expected_verdict for case in SEED_AGENT_EVAL_CASES if case.expected_verdict}
    assert verdicts == {
        "No red flags found",
        "Check these points",
        "High risk, do not pay or sign",
        "Could not verify",
    }


def test_agent_eval_fails_when_llm_invents_a_verdict() -> None:
    case = next(item for item in SEED_AGENT_EVAL_CASES if item.id == "agent-eval-03")
    invented = case.recorded_trace.model_copy(update={"tools": ["lookup_agency_tool"], "verdict": None})
    failures = score_agent_run(case, invented, "This agency is safe.")
    assert any("calculate_risk_score_tool" in item for item in failures)
    assert any("safe" in item for item in failures)


def test_trace_records_specialist_tool_and_source_url() -> None:
    agency = lookup_agency_tool(name="Lanka Horizon", phone="0779999999")
    event = SimpleNamespace(
        author="agency_vacancy_agent",
        get_function_calls=lambda: [SimpleNamespace(name="lookup_agency_tool", args={"name": "Lanka Horizon"})],
        get_function_responses=lambda: [SimpleNamespace(name="lookup_agency_tool", response=agency)],
    )
    trace = record_event(empty_trace(), event)
    assert "agency_vacancy_agent" in trace.specialists
    assert "lookup_agency_tool" in trace.tools
    assert any(url.startswith("https://") for url in trace.source_urls)
    assert collect_source_urls(agency)


def test_risk_report_verdict_comes_only_from_calculate_risk_score() -> None:
    missing = lookup_agency_tool(name="zzzz_nonexistent_agency_xyz")
    verdict = calculate_risk_score_tool(findings=missing["findings"])
    event = SimpleNamespace(
        author="risk_report_agent",
        get_function_calls=lambda: [SimpleNamespace(name="calculate_risk_score_tool", args={})],
        get_function_responses=lambda: [
            SimpleNamespace(name="calculate_risk_score_tool", response=verdict)
        ],
    )
    trace = record_event(empty_trace(), event)
    assert trace.verdict == verdict["verdict"]
    assert trace.verdict in {
        "No red flags found",
        "Check these points",
        "High risk, do not pay or sign",
        "Could not verify",
    }
