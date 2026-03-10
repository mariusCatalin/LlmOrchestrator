"""
Configuration loader for the LLM Orchestrator.

Loads settings from config.yaml and .env files.
"""

import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


_config: dict[str, Any] | None = None


def get_config_dir() -> Path:
    """Return the directory containing config.yaml."""
    return Path(__file__).resolve().parent.parent


def get_default_config_path() -> Path:
    """Return the default config.yaml path."""
    return get_config_dir() / "config.yaml"


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load and return the merged configuration.

    Priority: config.yaml values, overridden by .env variables where applicable.
    """
    global _config
    if _config is not None:
        return _config

    if config_path is None:
        config_path = get_default_config_path()

    config_path = Path(config_path)

    # Load .env file (look next to config.yaml)
    env_path = config_path.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)

    # Load YAML config
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    # Resolve env_var references in providers
    for _, provider_cfg in config.get("providers", {}).items():
        env_var = provider_cfg.get("env_var")
        if env_var:
            provider_cfg["_resolved_api_key"] = os.getenv(env_var, "")

    _config = config
    return _config


def get_provider_configs() -> dict[str, dict[str, Any]]:
    """Return the providers section of the config."""
    return load_config().get("providers", {})


def get_orchestrator_config() -> dict[str, Any]:
    """Return orchestrator settings."""
    return load_config().get("orchestrator", {})


def get_server_config() -> dict[str, Any]:
    """Return server host/port settings."""
    return load_config().get("server", {"host": "0.0.0.0", "port": 8080})


def get_cost_config() -> dict[str, dict[str, float]]:
    """Return pricing data per model."""
    return load_config().get("cost", {}).get("pricing", {})


def reload_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Force-reload the configuration (e.g. after user edits config.yaml)."""
    global _config
    _config = None
    return load_config(config_path)


def save_provider_enabled(name: str, enabled: bool, config_path: str | Path | None = None) -> dict[str, Any]:
    """Persist a provider's enabled flag to config.yaml and reload config."""
    if config_path is None:
        config_path = get_default_config_path()

    config_path = Path(config_path)

    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    providers = config.setdefault("providers", {})
    if name not in providers:
        raise KeyError(name)

    providers[name]["enabled"] = bool(enabled)

    with open(config_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f, sort_keys=False, allow_unicode=True)

    return reload_config(config_path)
