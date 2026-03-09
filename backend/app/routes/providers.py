"""
Provider management routes.
"""

import json
from typing import Any

from fastapi import APIRouter, Request

from ..config import get_provider_configs, load_config, reload_config
from ..routes.chat import get_orchestrator

router = APIRouter(prefix="/api", tags=["providers"])


@router.get("/providers")
async def list_providers():
    """List all configured providers with their status."""
    orch = get_orchestrator()
    providers = []

    for name, provider in orch.available_providers.items():
        info = provider.to_dict()
        try:
            info["auth_valid"] = await provider.validate()
        except Exception:
            info["auth_valid"] = False
        providers.append(info)

    return {"providers": providers}


@router.patch("/providers/{name}")
async def update_provider(name: str, request: Request):
    """Toggle a provider on/off."""
    body = await request.json()
    orch = get_orchestrator()

    provider = orch.get_provider(name)
    if provider is None:
        return {"error": f"Provider '{name}' not found"}, 404

    if "enabled" in body:
        provider.enabled = body["enabled"]

    return provider.to_dict()


@router.get("/orchestrator/models")
async def list_orchestrator_models():
    """List models available for use as the orchestrator."""
    orch = get_orchestrator()
    config = load_config()
    default_model = config.get("orchestrator", {}).get("default_model", "")

    models = []
    for name, provider in orch.available_providers.items():
        models.append({
            "name": name,
            "model": provider.model,
            "is_default": name == default_model,
        })

    return {"models": models, "default": default_model}
