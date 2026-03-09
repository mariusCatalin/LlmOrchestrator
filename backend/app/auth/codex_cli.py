"""
Auth provider that reads credentials from Codex CLI's stored auth.

Codex CLI stores its auth in ~/.codex/auth.json (or $CODEX_HOME/auth.json).
The file typically contains an API key or OAuth token.
"""

import json
import os
from pathlib import Path
from typing import Any

from .base import AuthProvider


def _default_codex_auth_path() -> Path:
    """Determine the default path to Codex CLI's auth.json."""
    codex_home = os.getenv("CODEX_HOME")
    if codex_home:
        return Path(codex_home) / "auth.json"
    return Path.home() / ".codex" / "auth.json"


class CodexCLIAuthProvider(AuthProvider):
    """Reads OpenAI credentials from Codex CLI's local auth store."""

    def __init__(self, auth_path: str | Path | None = None):
        self._auth_path = Path(auth_path) if auth_path else _default_codex_auth_path()

    async def get_credentials(self) -> dict[str, Any]:
        if not self._auth_path.exists():
            raise FileNotFoundError(
                f"Codex CLI auth file not found at {self._auth_path}. "
                "Please run 'codex login' to authenticate first."
            )

        with open(self._auth_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Codex CLI stores the token under various possible keys
        api_key = (
            data.get("api_key")
            or data.get("token")
            or data.get("access_token")
            or data.get("OPENAI_API_KEY")
        )

        if not api_key:
            raise ValueError(
                f"Could not extract API key from {self._auth_path}. "
                f"Found keys: {list(data.keys())}"
            )

        return {"api_key": api_key}

    async def validate(self) -> bool:
        try:
            creds = await self.get_credentials()
            return bool(creds.get("api_key"))
        except (FileNotFoundError, ValueError, json.JSONDecodeError):
            return False
