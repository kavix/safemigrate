"""Rate-limited multi-agent ADK chat endpoint."""

import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status

from carrer_agent.agents.traces import empty_trace, record_event
from carrer_agent.api.schemas import AgentChatRequest, AgentChatResponse
from carrer_agent.api.security import SlidingWindowRateLimiter, get_client_ip, require_agent_access
from carrer_agent.persistence import (
    async_database_url,
    configure_persistence,
    load_chat_trace,
    save_chat_trace,
)

_SESSION_SERVICE = None


def reset_session_service() -> None:
    """Drop the cached ADK session service. Used by tests."""
    global _SESSION_SERVICE
    _SESSION_SERVICE = None


def _session_service():
    """Return a durable ADK session store so chat turns survive restarts."""
    global _SESSION_SERVICE
    if _SESSION_SERVICE is None:
        configure_persistence()
        try:
            from google.adk.sessions import DatabaseSessionService

            _SESSION_SERVICE = DatabaseSessionService(db_url=async_database_url())
        except Exception:
            from google.adk.sessions import InMemorySessionService

            _SESSION_SERVICE = InMemorySessionService()
    return _SESSION_SERVICE


def create_agent_router(rate_limiter: Optional[SlidingWindowRateLimiter] = None) -> APIRouter:
    """Create router for /agent/chat backed by the SafeMigrate coordinator."""
    limit = int(os.getenv("SAFEMIGRATE_RATE_LIMIT_PER_MIN", "30"))
    limiter = rate_limiter or SlidingWindowRateLimiter(max_requests=limit, window_seconds=60)
    router = APIRouter()

    @router.post(
        "/agent/chat",
        response_model=AgentChatResponse,
        dependencies=[Depends(require_agent_access())],
    )
    async def agent_chat(req: AgentChatRequest, request: Request) -> AgentChatResponse:
        """Run the multi-agent SafeMigrate coordinator (local or RemoteA2aAgent)."""
        limiter.check(get_client_ip(request))

        from google.adk.runners import Runner
        from google.genai import types as genai_types

        from carrer_agent.agents.coordinator import get_default_coordinator

        session_service = _session_service()
        coordinator = get_default_coordinator()
        runner = Runner(
            agent=coordinator,
            app_name="safemigrate",
            session_service=session_service,
        )

        session = None
        if req.session_id:
            session = await session_service.get_session(
                app_name="safemigrate",
                user_id=req.user_id,
                session_id=req.session_id,
            )
        if session is None:
            session = await session_service.create_session(
                app_name="safemigrate",
                user_id=req.user_id,
                session_id=req.session_id,
            )

        content = genai_types.Content(
            role="user",
            parts=[genai_types.Part.from_text(text=req.message)],
        )
        reply_parts: list[str] = []
        trace = empty_trace(channel="chat")
        try:
            async for event in runner.run_async(
                user_id=req.user_id,
                session_id=session.id,
                new_message=content,
            ):
                record_event(trace, event)
                if event.is_final_response() and event.content and event.content.parts:
                    for part in event.content.parts:
                        if getattr(part, "text", None):
                            reply_parts.append(part.text)
        except Exception as exc:  # noqa: BLE001 — surface a safe client error
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The SafeMigrate assistant is unavailable. Use the deterministic checks or call SLBFE 1989.",
            ) from exc

        reply = "\n".join(reply_parts).strip()
        if not reply:
            reply = (
                "Could not verify. Please use the agency, fee, or full check forms, "
                "or call SLBFE 1989 for official help."
            )
        if trace.verdict and trace.verdict not in reply:
            reply = f"{trace.verdict}. {reply}"
        save_chat_trace(session.id, req.user_id, trace)
        return AgentChatResponse(
            session_id=session.id,
            reply=reply,
            traces=trace.steps,
            specialists=trace.specialists,
            tools=trace.tools,
            source_urls=trace.source_urls,
            verdict=trace.verdict,
            emergency=trace.emergency,
        )

    @router.get(
        "/agent/traces/{session_id}",
        response_model=AgentChatResponse,
        dependencies=[Depends(require_agent_access())],
    )
    def agent_trace(session_id: str) -> AgentChatResponse:
        """Return the persisted privacy-safe trace for a chat session."""
        trace = load_chat_trace(session_id)
        if trace is None:
            raise HTTPException(status_code=404, detail="Trace not found")
        return AgentChatResponse(
            session_id=session_id,
            reply="",
            traces=trace.steps,
            specialists=trace.specialists,
            tools=trace.tools,
            source_urls=trace.source_urls,
            verdict=trace.verdict,
            emergency=trace.emergency,
        )

    return router
