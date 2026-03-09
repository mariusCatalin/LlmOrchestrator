"""
Anthropic (Claude) provider.
"""

import time
from typing import AsyncIterator

import anthropic

from ..auth.base import AuthProvider
from ..cost import count_tokens_approx, get_model_pricing
from .base import CostEstimate, LLMProvider, LLMResponse


class AnthropicProvider(LLMProvider):
    """Anthropic Claude models."""

    def __init__(
        self,
        name: str,
        model: str,
        auth_provider: AuthProvider,
        enabled: bool = True,
    ):
        super().__init__(name, model, auth_provider, enabled)
        self._client: anthropic.AsyncAnthropic | None = None

    async def _get_client(self) -> anthropic.AsyncAnthropic:
        if self._client is None:
            creds = await self.auth_provider.get_credentials()
            self._client = anthropic.AsyncAnthropic(api_key=creds["api_key"])
        return self._client

    async def send(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        client = await self._get_client()
        messages = [{"role": "user", "content": prompt}]

        kwargs: dict = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 4096,
        }
        if system_prompt:
            kwargs["system"] = system_prompt

        start = time.monotonic()
        try:
            response = await client.messages.create(**kwargs)
            latency = (time.monotonic() - start) * 1000

            content = ""
            for block in response.content:
                if block.type == "text":
                    content += block.text

            input_tokens = response.usage.input_tokens
            output_tokens = response.usage.output_tokens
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
        messages = [{"role": "user", "content": prompt}]

        kwargs: dict = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 4096,
        }
        if system_prompt:
            kwargs["system"] = system_prompt

        async with client.messages.stream(**kwargs) as stream:
            async for text in stream.text_stream:
                yield text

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
