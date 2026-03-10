"""
Chat API route.
"""

import json
import logging
import uuid

from fastapi import APIRouter, HTTPException, Request
from sse_starlette.sse import EventSourceResponse

logger = logging.getLogger(__name__)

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


def _serialize_individual_response(resp) -> dict:
    return {
        "provider": resp.provider,
        "model": resp.model,
        "content": resp.content,
        "tokens_in": resp.input_tokens,
        "tokens_out": resp.output_tokens,
        "cost_usd": resp.cost_usd,
        "latency_ms": round(resp.latency_ms, 1),
        "error": resp.error,
    }


def _build_fallback_synthesis(responses, error: str | None = None) -> tuple[str, bool]:
    successful_responses = [
        resp for resp in responses
        if not resp.error and resp.content and resp.content.strip()
    ]

    if successful_responses:
        fallback = successful_responses[0].content.strip()
        if error:
            fallback = (
                "Synthesis is unavailable right now, so the first successful model "
                f"response is shown below.\n\nOriginal error: {error}\n\n{fallback}"
            )
        return fallback, True

    if error:
        return f"Synthesis failed and no provider returned a usable answer.\n\nError: {error}", True

    return "No provider returned a usable answer.", True


async def _persist_individual_responses(assistant_msg_id: str, responses) -> None:
    for resp in responses:
        resp_id = str(uuid.uuid4())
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
            pass  # Don't fail the request over a DB error


def _resolve_orchestrator_name(
    orch: Orchestrator,
    orchestrator_model: str | None,
) -> str:
    if orchestrator_model:
        return orchestrator_model

    if "gemini-2.5-pro" in orch.available_providers:
        return orch.available_providers["gemini-2.5-pro"].name

    if orch.available_providers:
        return next(iter(orch.available_providers.values())).name

    return "unknown"


@router.post("/chat")
async def chat(request: Request):
    """Run a chat turn.

    Request body:
    {
        "question": "What is quantum computing?",
        "conversation_id": null | "uuid",
        "orchestrator_model": null | "gemini-2.5-pro",
        "enabled_providers": null | ["gpt-4o", "claude-sonnet"],
        "stream": false
    }
    """
    body = await request.json()
    question: str = body.get("question", "").strip()
    conversation_id: str | None = body.get("conversation_id")
    orchestrator_model: str | None = body.get("orchestrator_model")
    enabled_providers: list[str] | None = body.get("enabled_providers")
    stream: bool = bool(body.get("stream"))

    logger.info(
        f"[CHAT] New request: conv={conversation_id or 'new'}, "
        f"orchestrator={orchestrator_model or 'default'}, "
        f"providers={enabled_providers or 'all_enabled'}, "
        f"stream={stream}"
    )

    if not question:
        raise HTTPException(status_code=400, detail="Question is required")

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

    async def run_chat_pipeline() -> dict:
        responses = await orch.fan_out(question, enabled_providers)
        await _persist_individual_responses(assistant_msg_id, responses)

        serialized_responses = [_serialize_individual_response(resp) for resp in responses]
        total_cost = round(sum(resp.cost_usd for resp in responses), 6)
        resolved_orchestrator = _resolve_orchestrator_name(orch, orchestrator_model)

        logger.info(
            f"[CHAT] Fan-out complete: {len(responses)} providers, "
            f"cost=${total_cost:.6f}"
        )
        for resp in responses:
            status = "OK" if not resp.error and resp.content else f"ERROR: {resp.error}"
            logger.info(f"[CHAT]   - {resp.provider}: {status}")

        synthesis_error = None
        used_fallback = False
        synthesis_content = ""

        logger.info(f"[CHAT] Starting synthesis with orchestrator: {resolved_orchestrator}")

        try:
            synthesis_response = await orch.synthesize(
                question, responses, orchestrator_model
            )
            synthesis_content = (synthesis_response.content or "").strip()
            synthesis_error = synthesis_response.error
            total_cost = round(total_cost + synthesis_response.cost_usd, 6)
            resolved_orchestrator = synthesis_response.provider or resolved_orchestrator
            logger.info(
                f"[CHAT] Synthesis complete: orchestrator={resolved_orchestrator}, "
                f"tokens={synthesis_response.input_tokens}/{synthesis_response.output_tokens}, "
                f"cost=${synthesis_response.cost_usd:.6f}"
            )
        except Exception as e:
            synthesis_error = str(e)
            logger.error(f"[CHAT] Synthesis failed: {synthesis_error}")

        if not synthesis_content:
            synthesis_content, used_fallback = _build_fallback_synthesis(
                responses, synthesis_error
            )

        await update_message_content(assistant_msg_id, synthesis_content)

        return {
            "conversation_id": conversation_id,
            "individual_responses": serialized_responses,
            "synthesis": {
                "content": synthesis_content,
                "orchestrator": resolved_orchestrator,
                "error": synthesis_error,
                "used_fallback": used_fallback,
            },
            "total_cost_usd": total_cost,
        }

    if not stream:
        return await run_chat_pipeline()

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
        await _persist_individual_responses(assistant_msg_id, responses)

        # Send each individual response
        actual_cost = 0.0
        for resp in responses:
            yield {
                "event": "individual",
                "data": json.dumps(_serialize_individual_response(resp)),
            }
            actual_cost += resp.cost_usd

        # --- Phase 3: Synthesize ---
        resolved_orchestrator = _resolve_orchestrator_name(orch, orchestrator_model)

        yield {
            "event": "status",
            "data": json.dumps({
                "phase": "synthesizing",
                "orchestrator": resolved_orchestrator,
            }),
        }

        synthesis_content = ""
        synthesis_error = None
        used_fallback = False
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
            synthesis_error = str(e)
            yield {
                "event": "error",
                "data": json.dumps({"error": synthesis_error}),
            }

        if not synthesis_content:
            synthesis_content, used_fallback = _build_fallback_synthesis(
                responses, synthesis_error
            )
            yield {
                "event": "synthesis",
                "data": json.dumps({"token": synthesis_content, "used_fallback": True}),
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
                "used_fallback": used_fallback,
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
