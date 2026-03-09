"""
Base class and registry for LLM providers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, AsyncIterator

from ..auth.base import AuthProvider


@dataclass
class CostEstimate:
    """Cost estimate for a query."""
    provider: str
    model: str
    input_tokens: int
    estimated_output_tokens: int
    input_cost_usd: float
    output_cost_usd: float

    @property
    def total_cost_usd(self) -> float:
        return self.input_cost_usd + self.output_cost_usd


@dataclass
class LLMResponse:
    """Complete response from a single LLM provider."""
    provider: str
    model: str
    content: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cost_usd: float
    error: str | None = None


class LLMProvider(ABC):
    """Abstract base for LLM providers."""

    def __init__(
        self,
        name: str,
        model: str,
        auth_provider: AuthProvider,
        enabled: bool = True,
    ):
        self.name = name
        self.model = model
        self.auth_provider = auth_provider
        self.enabled = enabled

    @abstractmethod
    async def send(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        """Send a prompt and return the complete response."""
        ...

    @abstractmethod
    async def stream(
        self, prompt: str, system_prompt: str | None = None
    ) -> AsyncIterator[str]:
        """Send a prompt and yield response tokens as they arrive."""
        ...

    @abstractmethod
    def estimate_cost(
        self, prompt: str, estimated_output_tokens: int = 500
    ) -> CostEstimate:
        """Estimate the cost of a query before sending it."""
        ...

    async def validate(self) -> bool:
        """Check if the provider is configured correctly."""
        return await self.auth_provider.validate()

    def to_dict(self) -> dict[str, Any]:
        """Serialize provider info for the API."""
        return {
            "name": self.name,
            "model": self.model,
            "enabled": self.enabled,
            "provider_type": self.__class__.__name__,
        }
