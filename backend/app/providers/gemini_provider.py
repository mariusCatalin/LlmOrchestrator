"""
Google Gemini provider — works with direct API key or Gemini CLI auth.
"""

import asyncio
import time
from typing import AsyncIterator

from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials

from ..auth.base import AuthProvider
from ..cost import count_tokens_approx, get_model_pricing
from .base import CostEstimate, LLMProvider, LLMResponse


class GeminiProvider(LLMProvider):
    """Google Gemini models."""

    def __init__(
        self,
        name: str,
        model: str,
        auth_provider: AuthProvider,
        enabled: bool = True,
    ):
        super().__init__(name, model, auth_provider, enabled)
        self._client: genai.Client | None = None

    async def _get_auth_mode(self) -> tuple[str, dict]:
        creds = await self.auth_provider.get_credentials()
        if creds.get("api_key"):
            return "sdk", creds
        if creds.get("token"):
            return "cli", creds
        return "sdk", creds

    async def _get_client(self) -> genai.Client:
        if self._client is None:
            creds = await self.auth_provider.get_credentials()
            api_key = creds.get("api_key")
            if api_key:
                self._client = genai.Client(api_key=api_key)
            else:
                token = creds.get("token")
                if token:
                    credentials = Credentials(
                        token=token,
                        refresh_token=creds.get("refresh_token"),
                        client_id=creds.get("client_id"),
                        client_secret=creds.get("client_secret"),
                        token_uri=creds.get("token_uri", "https://oauth2.googleapis.com/token"),
                    )
                    self._client = genai.Client(credentials=credentials)
                else:
                    self._client = genai.Client()
        return self._client

    def _compose_prompt(self, prompt: str, system_prompt: str | None = None) -> str:
        if not system_prompt:
            return prompt
        return f"System instruction:\n{system_prompt}\n\nUser request:\n{prompt}"

    async def _run_cli(self, prompt: str, system_prompt: str | None = None) -> str:
        # Force neutral context - prevent project-specific interpretations
        neutral_system = (
            "You are a helpful AI assistant. Answer questions directly based on your knowledge. "
            "Do not assume the user is asking about software development, code repositories, "
            "or technical projects unless explicitly mentioned in the question."
        )
        if system_prompt:
            neutral_system = f"{neutral_system}\n\n{system_prompt}"
        full_prompt = self._compose_prompt(prompt, neutral_system)
        proc = await asyncio.create_subprocess_exec(
            "gemini",
            "-p",
            full_prompt,
            "--output-format",
            "text",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd="/tmp",
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            err = stderr.decode("utf-8", errors="replace").strip() or "Gemini CLI failed"
            raise RuntimeError(err)
        return stdout.decode("utf-8", errors="replace").strip()

    async def send(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        auth_mode, _ = await self._get_auth_mode()
        start = time.monotonic()

        try:
            if auth_mode == "cli":
                content = await self._run_cli(prompt, system_prompt)
                latency = (time.monotonic() - start) * 1000
                input_tokens = count_tokens_approx(prompt)
                output_tokens = count_tokens_approx(content)
            else:
                client = await self._get_client()
                config = None
                if system_prompt:
                    config = types.GenerateContentConfig(
                        system_instruction=system_prompt,
                    )

                response = await client.aio.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=config,
                )
                latency = (time.monotonic() - start) * 1000

                content = response.text or ""
                input_tokens = 0
                output_tokens = 0
                if response.usage_metadata:
                    input_tokens = response.usage_metadata.prompt_token_count or 0
                    output_tokens = response.usage_metadata.candidates_token_count or 0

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
        auth_mode, _ = await self._get_auth_mode()

        if auth_mode == "cli":
            content = await self._run_cli(prompt, system_prompt)
            if content:
                yield content
            return

        client = await self._get_client()

        config = None
        if system_prompt:
            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
            )

        async for chunk in await client.aio.models.generate_content_stream(
            model=self.model,
            contents=prompt,
            config=config,
        ):
            if chunk.text:
                yield chunk.text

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
