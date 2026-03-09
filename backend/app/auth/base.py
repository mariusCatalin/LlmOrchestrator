"""
Base class for auth providers.
"""

from abc import ABC, abstractmethod
from typing import Any


class AuthProvider(ABC):
    """Abstract base for credential providers."""

    @abstractmethod
    async def get_credentials(self) -> dict[str, Any]:
        """Return credentials dict.

        The shape depends on the provider type:
        - api_key   → {"api_key": "sk-..."}
        - codex_cli → {"api_key": "sk-..."}  (read from file)
        - gemini_cli → {"token": "ya29...", "project": "..."} or {"api_key": "..."}
        """
        ...

    @abstractmethod
    async def validate(self) -> bool:
        """Check whether credentials can be loaded successfully."""
        ...
