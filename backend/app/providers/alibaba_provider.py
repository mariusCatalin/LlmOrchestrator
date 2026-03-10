"""
Alibaba Cloud Model Studio Coding Plan provider — uses Anthropic-compatible API.
Supports Qwen, GLM, MiniMax, and Kimi models.
"""

import time
from typing import AsyncIterator

import httpx

from ..auth.base import AuthProvider
from ..cost import count_tokens_approx, get_model_pricing
from .base import CostEstimate, LLMProvider, LLMResponse


class AlibabaProvider(LLMProvider):
    """Alibaba Cloud Model Studio Coding Plan models via Anthropic-compatible API."""

    BASE_URL = "https://coding-intl.dashscope.aliyuncs.com/apps/anthropic/v1"

    def __init__(
        self,
        name: str,
        model: str,
        auth_provider: AuthProvider,
        enabled: bool = True,
    ):
        super().__init__(name, model, auth_provider, enabled)
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            creds = await self.auth_provider.get_credentials()
            self._client = httpx.AsyncClient(
                base_url=self.BASE_URL,
                headers={
                    "Authorization": f"Bearer {creds['api_key']}",
                    "Content-Type": "application/json",
                },
                timeout=120.0,
            )
        return self._client

    async def send(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        client = await self._get_client()

        messages = [{"role": "user", "content": prompt}]

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 4096,
        }
        if system_prompt:
            payload["system"] = system_prompt

        start = time.monotonic()
        try:
            response = await client.post("/messages", json=payload)
            latency = (time.monotonic() - start) * 1000

            if response.status_code != 200:
                return LLMResponse(
                    provider=self.name,
                    model=self.model,
                    content="",
                    input_tokens=0,
                    output_tokens=0,
                    latency_ms=latency,
                    cost_usd=0.0,
                    error=f"HTTP {response.status_code}: {response.text[:200]}",
                )

            data = response.json()
            content = ""
            for block in data.get("content", []):
                if block.get("type") == "text":
                    content += block.get("text", "")

            usage = data.get("usage", {})
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)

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

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 4096,
            "stream": True,
        }
        if system_prompt:
            payload["system"] = system_prompt

        async with client.stream("POST", "/messages", json=payload) as response:
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    try:
                        import json
                        data = json.loads(data_str)
                        delta = data.get("delta", {})
                        if delta.get("type") == "text_delta":
                            yield delta.get("text", "")
                    except json.JSONDecodeError:
                        continue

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
