"""
Auth provider that reads credentials from Codex CLI's stored auth.

Codex CLI stores its auth in ~/.codex/auth.json (or $CODEX_HOME/auth.json).
Supports both API key and OAuth token authentication.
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

        # Strategy 1: Direct API key at root level
        api_key = (
            data.get("api_key")
            or data.get("token")
            or data.get("access_token")
        )
        
        # Strategy 2: OPENAI_API_KEY at root level
        if not api_key:
            openai_key = data.get("OPENAI_API_KEY")
            if openai_key:
                api_key = openai_key

        # Strategy 3: OAuth tokens from 'tokens' field (new Codex CLI format)
        if not api_key and "tokens" in data:
            tokens = data["tokens"]
            if isinstance(tokens, dict):
                # Try to get access_token from OAuth tokens
                oauth_access_token = tokens.get("access_token")
                if oauth_access_token:
                    return {
                        "api_key": None,
                        "oauth_token": oauth_access_token,
                        "refresh_token": tokens.get("refresh_token"),
                        "id_token": tokens.get("id_token"),
                        "account_id": tokens.get("account_id"),
                    }

        if not api_key:
            raise ValueError(
                f"Could not extract API key or OAuth token from {self._auth_path}. "
                f"Found keys: {list(data.keys())}"
            )

        return {"api_key": api_key}

    async def validate(self) -> bool:
        try:
            creds = await self.get_credentials()
            return bool(creds.get("api_key") or creds.get("oauth_token"))
        except (FileNotFoundError, ValueError, json.JSONDecodeError):
            return False
