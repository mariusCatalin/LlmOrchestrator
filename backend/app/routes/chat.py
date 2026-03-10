"""
Chat API route — SSE streaming endpoint.
"""

import json
import uuid

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from ..database import (
    create_conversation,
    save_individual_response,
    save_message,
    update_message_content,
)
from ..orchestrator import Orchestrator

router = APIRouter(prefix="/api", tags=["chat"])

# The orchestrator instance is set during app startup
_orchestrator: Orchestrator | None = None


def set_orchestrator(orch: Orchestrator) -> None:
    global _orchestrator
    _orchestrator = orch


def get_orchestrator() -> Orchestrator:
    if _orchestrator is None:
        raise RuntimeError("Orchestrator not initialized")
    return _orchestrator


@router.post("/chat")
async def chat(request: Request):
    """Stream a chat response via SSE.

    Request body:
    {
        "question": "What is quantum computing?",
        "conversation_id": null | "uuid",
        "orchestrator_model": null | "gemini-2.5-pro",
        "enabled_providers": null | ["gpt-4o", "claude-sonnet"]
    }
    """
    body = await request.json()
    question: str = body.get("question", "").strip()
    conversation_id: str | None = body.get("conversation_id")
    orchestrator_model: str | None = body.get("orchestrator_model")
    enabled_providers: list[str] | None = body.get("enabled_providers")

    if not question:
        return {"error": "Question is required"}

    orch = get_orchestrator()

    # Create or reuse conversation
    if not conversation_id:
        conversation_id = str(uuid.uuid4())
        title = question[:80] + ("..." if len(question) > 80 else "")
        await create_conversation(conversation_id, title)

    # Save user message
    user_msg_id = str(uuid.uuid4())
    await save_message(user_msg_id, conversation_id, "user", question)

    # Save a placeholder assistant message now so individual responses attach
    # to the assistant turn and load correctly from history.
    assistant_msg_id = str(uuid.uuid4())
    await save_message(assistant_msg_id, conversation_id, "assistant", "")

    async def event_stream():
        # --- Phase 1: Cost estimate ---
        try:
            cost_estimate = orch.estimate_total_cost(
                question, enabled_providers, orchestrator_model
            )
            yield {
                "event": "cost_estimate",
                "data": json.dumps(cost_estimate),
            }
        except Exception as e:
            yield {
                "event": "cost_estimate",
                "data": json.dumps({"error": str(e), "total_usd": 0}),
            }

        # --- Phase 2: Fan-out to providers ---
        provider_names = enabled_providers or list(orch.enabled_providers.keys())
        yield {
            "event": "status",
            "data": json.dumps({
                "phase": "querying",
                "providers": provider_names,
                "conversation_id": conversation_id,
            }),
        }

        responses = await orch.fan_out(question, enabled_providers)

        # Send each individual response
        actual_cost = 0.0
        for resp in responses:
            resp_id = str(uuid.uuid4())
            yield {
                "event": "individual",
                "data": json.dumps({
                    "provider": resp.provider,
                    "model": resp.model,
                    "content": resp.content,
                    "tokens_in": resp.input_tokens,
                    "tokens_out": resp.output_tokens,
                    "cost_usd": resp.cost_usd,
                    "latency_ms": round(resp.latency_ms, 1),
                    "error": resp.error,
                }),
            }
            actual_cost += resp.cost_usd

            # Persist individual response on the assistant message so history loads correctly.
            try:
                await save_individual_response(
                    resp_id=resp_id,
                    message_id=assistant_msg_id,
                    provider=resp.provider,
                    model=resp.model,
                    content=resp.content,
                    tokens_in=resp.input_tokens,
                    tokens_out=resp.output_tokens,
                    cost_usd=resp.cost_usd,
                    latency_ms=resp.latency_ms,
                    error=resp.error,
                )
            except Exception:
                pass  # Don't fail the stream over a DB error

        # --- Phase 3: Synthesize ---
        resolved_orchestrator = (
            orchestrator_model
            or orch.available_providers.get(
                "gemini-2.5-pro", next(iter(orch.available_providers.values()), None)
            ).name
            if orch.available_providers
            else "unknown"
        )

        yield {
            "event": "status",
            "data": json.dumps({
                "phase": "synthesizing",
                "orchestrator": resolved_orchestrator,
            }),
        }

        synthesis_content = ""
        try:
            async for token in orch.synthesize_stream(
                question, responses, orchestrator_model
            ):
                synthesis_content += token
                yield {
                    "event": "synthesis",
                    "data": json.dumps({"token": token}),
                }
        except Exception as e:
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)}),
            }

        # Save synthesized response into the placeholder assistant message.
        if synthesis_content:
            await update_message_content(assistant_msg_id, synthesis_content)

        # --- Phase 4: Done ---
        yield {
            "event": "done",
            "data": json.dumps({
                "conversation_id": conversation_id,
                "total_cost_usd": round(actual_cost, 6),
            }),
        }

    return EventSourceResponse(event_stream())


@router.post("/estimate")
async def estimate_cost(request: Request):
    """Estimate the cost of a query without sending it."""
    body = await request.json()
    question: str = body.get("question", "")
    orchestrator_model: str | None = body.get("orchestrator_model")
    enabled_providers: list[str] | None = body.get("enabled_providers")

    orch = get_orchestrator()
    estimate = orch.estimate_total_cost(question, enabled_providers, orchestrator_model)
    return estimate
