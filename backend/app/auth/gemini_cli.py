"""
Auth provider that reads credentials from Gemini CLI's stored auth.

Gemini CLI stores settings in ~/.gemini and may cache OAuth credentials locally.
It also supports API keys via ~/.gemini/.env files.
"""

import json
from pathlib import Path
from typing import Any

from .base import AuthProvider


def _default_gemini_dir() -> Path:
    """Return the default Gemini CLI config directory."""
    return Path.home() / ".gemini"


class GeminiCLIAuthProvider(AuthProvider):
    """Reads Google Gemini credentials from Gemini CLI's local auth store."""

    def __init__(self, auth_path: str | Path | None = None):
        self._gemini_dir = Path(auth_path) if auth_path else _default_gemini_dir()

    async def get_credentials(self) -> dict[str, Any]:
        # Strategy 1: Check for API key in .env file
        api_key = self._try_env_file()
        if api_key:
            return {"api_key": api_key}

        # Strategy 2: Check settings.json for an API key
        api_key = self._try_settings_json()
        if api_key:
            return {"api_key": api_key}

        # Strategy 3: Try Gemini CLI OAuth credentials
        oauth_creds = self._try_oauth_credentials()
        if oauth_creds:
            return oauth_creds

        raise ValueError(
            f"Could not find Gemini credentials in {self._gemini_dir}. "
            "Please run 'gemini auth login' or set GOOGLE_API_KEY in "
            f"{self._gemini_dir / '.env'}."
        )

    def _try_env_file(self) -> str | None:
        """Check for GOOGLE_API_KEY or GEMINI_API_KEY in .env file."""
        env_file = self._gemini_dir / ".env"
        if not env_file.exists():
            return None

        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip("'\"")
                if key in ("GOOGLE_API_KEY", "GEMINI_API_KEY") and value:
                    return value
        return None

    def _try_settings_json(self) -> str | None:
        """Check settings.json for an API key."""
        settings_file = self._gemini_dir / "settings.json"
        if not settings_file.exists():
            return None

        try:
            with open(settings_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return (
                data.get("api_key")
                or data.get("GOOGLE_API_KEY")
                or data.get("GEMINI_API_KEY")
            )
        except (json.JSONDecodeError, KeyError):
            return None

    def _try_oauth_credentials(self) -> dict[str, Any] | None:
        """Try to load Gemini CLI OAuth credentials.

        Gemini CLI commonly stores these in ~/.gemini/oauth_creds.json.
        """
        oauth_paths = [
            self._gemini_dir / "oauth_creds.json",
            self._gemini_dir / "credentials.json",
            self._gemini_dir / "application_default_credentials.json",
            Path.home() / ".config" / "gcloud" / "application_default_credentials.json",
        ]

        for cred_path in oauth_paths:
            if not cred_path.exists():
                continue

            try:
                with open(cred_path, "r", encoding="utf-8") as f:
                    cred_data = json.load(f)
            except json.JSONDecodeError:
                continue

            access_token = cred_data.get("access_token") or cred_data.get("token")
            refresh_token = cred_data.get("refresh_token")

            if access_token:
                return {
                    "token": access_token,
                    "refresh_token": refresh_token,
                    "client_id": cred_data.get("client_id"),
                    "client_secret": cred_data.get("client_secret"),
                    "token_uri": cred_data.get("token_uri", "https://oauth2.googleapis.com/token"),
                }

        return None

    async def validate(self) -> bool:
        try:
            creds = await self.get_credentials()
            return bool(creds.get("api_key") or creds.get("token"))
        except (ValueError, FileNotFoundError):
            return False
