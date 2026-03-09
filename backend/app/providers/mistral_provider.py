"""
Mistral AI provider.
"""

import time
from typing import AsyncIterator

from mistralai import Mistral

from ..auth.base import AuthProvider
from ..cost import count_tokens_approx, get_model_pricing
from .base import CostEstimate, LLMProvider, LLMResponse


class MistralProvider(LLMProvider):
    """Mistral AI models."""

    def __init__(
        self,
        name: str,
        model: str,
        auth_provider: AuthProvider,
        enabled: bool = True,
    ):
        super().__init__(name, model, auth_provider, enabled)
        self._client: Mistral | None = None

    async def _get_client(self) -> Mistral:
        if self._client is None:
            creds = await self.auth_provider.get_credentials()
            self._client = Mistral(api_key=creds["api_key"])
        return self._client

    async def send(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        client = await self._get_client()
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        start = time.monotonic()
        try:
            response = await client.chat.complete_async(
                model=self.model,
                messages=messages,
            )
            latency = (time.monotonic() - start) * 1000

            content = response.choices[0].message.content or ""
            input_tokens = response.usage.prompt_tokens if response.usage else 0
            output_tokens = response.usage.completion_tokens if response.usage else 0

            pricing = get_model_pricing(self.name)
            cost = 0.0
            if pricing:
                cost = (
                    input_tokens * pricing["input"] / 1_000_000
                    + output_tokens * pricing["output"] / 1_000_000
                )

            return LLMResponse(
                provider=self.name,
                model=self.model,
                content=content,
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

        response = await client.chat.stream_async(
            model=self.model,
            messages=messages,
        )

        async for event in response:
            if (
                event.data
                and event.data.choices
                and event.data.choices[0].delta
                and event.data.choices[0].delta.content
            ):
                yield event.data.choices[0].delta.content

    def estimate_cost(
        self, prompt: str, estimated_output_tokens: int = 500
    ) -> CostEstimate:
        input_tokens = count_tokens_approx(prompt)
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
