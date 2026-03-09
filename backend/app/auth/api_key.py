"""
Direct API-key auth provider.
"""

from typing import Any

from .base import AuthProvider


class APIKeyAuthProvider(AuthProvider):
    """Provides credentials from a direct API key (config or env var)."""

    def __init__(self, api_key: str):
        self._api_key = api_key

    async def get_credentials(self) -> dict[str, Any]:
        if not self._api_key:
            raise ValueError("API key is empty. Check your .env or config.yaml.")
        return {"api_key": self._api_key}

    async def validate(self) -> bool:
        return bool(self._api_key)
