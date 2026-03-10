"""
OpenAI provider — works with direct API key or Codex CLI auth.
For Codex CLI OAuth tokens, falls back to using the CLI directly.
"""

import asyncio
import time
from typing import AsyncIterator

import openai

from ..auth.base import AuthProvider
from ..cost import count_tokens_openai, get_model_pricing
from .base import CostEstimate, LLMProvider, LLMResponse


class OpenAIProvider(LLMProvider):
    """OpenAI chat completions via API or Codex CLI fallback."""

    def __init__(
        self,
        name: str,
        model: str,
        auth_provider: AuthProvider,
        enabled: bool = True,
    ):
        super().__init__(name, model, auth_provider, enabled)
        self._client: openai.AsyncOpenAI | None = None
        self._use_cli_fallback: bool = False

    async def _get_client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            creds = await self.auth_provider.get_credentials()
            
            # Try API key first
            api_key = creds.get("api_key")
            if api_key:
                self._client = openai.AsyncOpenAI(api_key=api_key)
            else:
                # Fall back to OAuth token
                oauth_token = creds.get("oauth_token")
                if oauth_token:
                    # Try to use OAuth token as API key
                    # If this fails, we'll use CLI fallback
                    self._client = openai.AsyncOpenAI(api_key=oauth_token)
                else:
                    raise ValueError("No API key or OAuth token available")
                    
        return self._client

    async def _run_cli(self, prompt: str, system_prompt: str | None = None) -> str:
        """Run Codex CLI as fallback for OAuth tokens."""
        full_prompt = prompt
        if system_prompt:
            full_prompt = f"{system_prompt}\n\n{prompt}"
        
        proc = await asyncio.create_subprocess_exec(
            "codex", "exec", "-m", self.model, "--full-auto", full_prompt,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Codex CLI failed: {err[:200]}")
        
        return stdout.decode("utf-8", errors="replace").strip()

    async def send(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        start = time.monotonic()
        
        # Check if we should use CLI fallback
        creds = await self.auth_provider.get_credentials()
        use_cli = creds.get("oauth_token") is not None and creds.get("api_key") is None
        
        if use_cli:
            # Use Codex CLI for OAuth tokens
            try:
                content = await self._run_cli(prompt, system_prompt)
                latency = (time.monotonic() - start) * 1000
                
                # Estimate tokens
                input_tokens = count_tokens_openai(prompt, self.model)
                output_tokens = count_tokens_openai(content, self.model)
                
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
        else:
            # Use OpenAI API directly
            client = await self._get_client()
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})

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
        creds = await self.auth_provider.get_credentials()
        use_cli = creds.get("oauth_token") is not None and creds.get("api_key") is None
        
        if use_cli:
            # CLI fallback doesn't support true streaming, yield entire response
            content = await self._run_cli(prompt, system_prompt)
            if content:
                yield content
            return
        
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
