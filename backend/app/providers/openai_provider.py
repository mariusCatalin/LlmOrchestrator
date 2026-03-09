"""
OpenAI provider — works with direct API key or Codex CLI auth.
"""

import time
from typing import AsyncIterator

import openai

from ..auth.base import AuthProvider
from ..cost import count_tokens_openai, get_model_pricing
from .base import CostEstimate, LLMProvider, LLMResponse


class OpenAIProvider(LLMProvider):
    """OpenAI chat completions (GPT-4o, GPT-4o-mini, etc.)."""

    def __init__(
        self,
        name: str,
        model: str,
        auth_provider: AuthProvider,
        enabled: bool = True,
    ):
        super().__init__(name, model, auth_provider, enabled)
        self._client: openai.AsyncOpenAI | None = None

    async def _get_client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            creds = await self.auth_provider.get_credentials()
            self._client = openai.AsyncOpenAI(api_key=creds["api_key"])
        return self._client

    async def send(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        client = await self._get_client()
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        start = time.monotonic()
        try:
            response = await client.chat.completions.create(
                model=self.model,
                messages=messages,
            )
            latency = (time.monotonic() - start) * 1000

            usage = response.usage
            pricing = get_model_pricing(self.name)
            cost = 0.0
            input_tokens = usage.prompt_tokens if usage else 0
            output_tokens = usage.completion_tokens if usage else 0
            if pricing and usage:
                cost = (
                    input_tokens * pricing["input"] / 1_000_000
                    + output_tokens * pricing["output"] / 1_000_000
                )

            return LLMResponse(
                provider=self.name,
                model=self.model,
                content=response.choices[0].message.content or "",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency,
                cost_usd=cost,
            )
        except Exception as e:
            latency = (time.monotonic() - start) * 1000
            return LLMResponse(
                provider=self.name,
                model=self.model,
                content="",
                input_tokens=0,
                output_tokens=0,
                latency_ms=latency,
                cost_usd=0.0,
                error=str(e),
            )

    async def stream(
        self, prompt: str, system_prompt: str | None = None
    ) -> AsyncIterator[str]:
        client = await self._get_client()
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await client.chat.completions.create(
            model=self.model,
            messages=messages,
            stream=True,
        )

        async for chunk in response:
            delta = chunk.choices[0].delta if chunk.choices else None
            if delta and delta.content:
                yield delta.content

    def estimate_cost(
        self, prompt: str, estimated_output_tokens: int = 500
    ) -> CostEstimate:
        input_tokens = count_tokens_openai(prompt, self.model)
        pricing = get_model_pricing(self.name)
        input_cost = input_tokens * pricing["input"] / 1_000_000 if pricing else 0.0
        output_cost = (
            estimated_output_tokens * pricing["output"] / 1_000_000 if pricing else 0.0
        )

        return CostEstimate(
            provider=self.name,
            model=self.model,
            input_tokens=input_tokens,
            estimated_output_tokens=estimated_output_tokens,
            input_cost_usd=input_cost,
            output_cost_usd=output_cost,
        )
