"""
Orchestration engine — fan-out, collect, synthesize.

This is the core logic that:
1. Sends a user question to all enabled LLM providers in parallel
2. Collects their responses
3. Builds a meta-prompt with all responses
4. Sends it to the orchestrator model for synthesis (with streaming)
"""

import asyncio
import json
import logging
import uuid
from typing import Any, AsyncIterator

from .config import get_orchestrator_config
from .cost import count_tokens_approx, get_model_pricing
from .providers.base import LLMProvider, LLMResponse

logger = logging.getLogger(__name__)


class Orchestrator:
    """Manages the fan-out → collect → synthesize pipeline."""

    def __init__(self, providers: dict[str, LLMProvider]):
        self._providers = providers

    @property
    def available_providers(self) -> dict[str, LLMProvider]:
        return self._providers

    @property
    def enabled_providers(self) -> dict[str, LLMProvider]:
        return {k: v for k, v in self._providers.items() if v.enabled}

    def get_provider(self, name: str) -> LLMProvider | None:
        return self._providers.get(name)

    async def fan_out(
        self,
        question: str,
        provider_names: list[str] | None = None,
    ) -> list[LLMResponse]:
        """Send the question to all selected providers in parallel.

        Args:
            question: The user's question.
            provider_names: Optional list of provider names to use.
                           If None, uses all enabled providers.

        Returns:
            List of LLMResponse objects from each provider.
        """
        if provider_names:
            providers = {
                k: v for k, v in self._providers.items()
                if k in provider_names and v.enabled
            }
        else:
            providers = self.enabled_providers

        provider_list = list(providers.keys())
        logger.info(f"[ORCHESTRATOR] Fan-out to {len(provider_list)} providers: {provider_list}")

        if not providers:
            logger.warning("[ORCHESTRATOR] No providers available for fan-out")
            return []

        tasks = [
            provider.send(question)
            for provider in providers.values()
        ]

        responses = await asyncio.gather(*tasks, return_exceptions=True)

        results = []
        for resp in responses:
            if isinstance(resp, Exception):
                # Wrap exceptions in an error response
                results.append(LLMResponse(
                    provider="unknown",
                    model="unknown",
                    content="",
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=0,
                    cost_usd=0,
                    error=str(resp),
                ))
            else:
                results.append(resp)

        return results

    def build_synthesis_prompt(
        self, question: str, responses: list[LLMResponse]
    ) -> str:
        """Build the meta-prompt that includes all individual responses."""
        parts = [f"## Original Question\n\n{question}\n\n## Model Responses\n"]

        for i, resp in enumerate(responses, 1):
            if resp.error:
                parts.append(
                    f"### Response {i} — {resp.provider} ({resp.model}) [ERROR]\n\n"
                    f"Error: {resp.error}\n"
                )
            else:
                parts.append(
                    f"### Response {i} — {resp.provider} ({resp.model})\n\n"
                    f"{resp.content}\n"
                )

        parts.append(
            "\n## Your Task\n\n"
            "Provide a comprehensive response that includes:\n\n"
            "1. **Synthesized Answer**: Combine the insights from all responses "
            "into the best possible answer to the original question.\n\n"
            "2. **Model Analysis** (brief):\n"
            "   - **Best response**: Which model performed best and why (accuracy, completeness, clarity)\n"
            "   - **Weakest response**: Which model performed worst and why (missing points, errors, vagueness)\n\n"
            "Keep the analysis concise (2-3 sentences per model)."
        )

        return "\n".join(parts)

    async def synthesize_stream(
        self,
        question: str,
        responses: list[LLMResponse],
        orchestrator_name: str | None = None,
    ) -> AsyncIterator[str]:
        """Stream the synthesis from the orchestrator model.

        Args:
            question: Original user question.
            responses: Individual LLM responses.
            orchestrator_name: Name of the provider to use for synthesis.
                             If None, uses the default from config.

        Yields:
            Tokens from the orchestrator's streaming response.
        """
        config = get_orchestrator_config()

        if orchestrator_name is None:
            orchestrator_name = config.get("default_model", "gemini-2.5-pro")

        orchestrator = self.get_provider(orchestrator_name)
        if orchestrator is None:
            raise ValueError(
                f"Orchestrator model '{orchestrator_name}' not found. "
                f"Available: {list(self._providers.keys())}"
            )

        system_prompt = config.get("system_prompt", "")
        synthesis_prompt = self.build_synthesis_prompt(question, responses)

        async for token in orchestrator.stream(synthesis_prompt, system_prompt):
            yield token

    async def synthesize(
        self,
        question: str,
        responses: list[LLMResponse],
        orchestrator_name: str | None = None,
    ) -> LLMResponse:
        """Return a complete synthesized response from the orchestrator model."""
        config = get_orchestrator_config()

        if orchestrator_name is None:
            orchestrator_name = config.get("default_model", "gemini-2.5-pro")

        logger.info(f"[ORCHESTRATOR] Synthesizing with model: {orchestrator_name}")

        orchestrator = self.get_provider(orchestrator_name)
        if orchestrator is None:
            logger.error(
                f"[ORCHESTRATOR] Orchestrator '{orchestrator_name}' not found. "
                f"Available: {list(self._providers.keys())}"
            )
            raise ValueError(
                f"Orchestrator model '{orchestrator_name}' not found. "
                f"Available: {list(self._providers.keys())}"
            )

        system_prompt = config.get("system_prompt", "")
        synthesis_prompt = self.build_synthesis_prompt(question, responses)
        response = await orchestrator.send(synthesis_prompt, system_prompt)

        if response.error:
            logger.error(f"[ORCHESTRATOR] Synthesis error: {response.error}")
        else:
            logger.info(
                f"[ORCHESTRATOR] Synthesis complete: "
                f"tokens={response.input_tokens}/{response.output_tokens}, "
                f"cost=${response.cost_usd:.6f}, "
                f"latency={response.latency_ms:.0f}ms"
            )

        return response

    def estimate_total_cost(
        self,
        question: str,
        provider_names: list[str] | None = None,
        orchestrator_name: str | None = None,
    ) -> dict[str, Any]:
        """Estimate total cost before running the query.

        Returns breakdown by provider + orchestrator + total.
        """
        if provider_names:
            providers = {
                k: v for k, v in self._providers.items()
                if k in provider_names and v.enabled
            }
        else:
            providers = self.enabled_providers

        config = get_orchestrator_config()
        if orchestrator_name is None:
            orchestrator_name = config.get("default_model", "gemini-2.5-pro")

        breakdown: dict[str, Any] = {}
        total = 0.0

        # Cost for each responder
        for name, provider in providers.items():
            estimate = provider.estimate_cost(question)
            breakdown[name] = {
                "input_tokens": estimate.input_tokens,
                "estimated_output_tokens": estimate.estimated_output_tokens,
                "cost_usd": round(estimate.total_cost_usd, 6),
            }
            total += estimate.total_cost_usd

        # Estimate orchestrator cost
        # Input = all responses concatenated (~500 tokens each) + question
        estimated_synthesis_input = (
            count_tokens_approx(question)
            + len(providers) * 500  # estimated avg response length
            + 200  # system prompt overhead
        )
        orchestrator_pricing = get_model_pricing(orchestrator_name)
        orchestrator_cost = 0.0
        if orchestrator_pricing:
            orchestrator_cost = (
                estimated_synthesis_input * orchestrator_pricing["input"] / 1_000_000
                + 500 * orchestrator_pricing["output"] / 1_000_000
            )

        breakdown["_orchestrator"] = {
            "model": orchestrator_name,
            "estimated_input_tokens": estimated_synthesis_input,
            "estimated_output_tokens": 500,
            "cost_usd": round(orchestrator_cost, 6),
        }
        total += orchestrator_cost

        return {
            "breakdown": breakdown,
            "total_usd": round(total, 6),
        }
