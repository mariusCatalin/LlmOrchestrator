"""
LLM Orchestrator — FastAPI Application

Lightweight server that fans out questions to multiple LLM providers,
collects responses, and synthesizes a final answer via a user-selected
orchestrator model. Designed for Raspberry Pi 4B deployment.
"""

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Configure logging early
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import get_provider_configs, get_server_config, load_config
from .database import init_db
from .orchestrator import Orchestrator
from .routes import chat, history, providers

# --- Auth imports ---
from .auth.api_key import APIKeyAuthProvider
from .auth.codex_cli import CodexCLIAuthProvider
from .auth.gemini_cli import GeminiCLIAuthProvider

# --- Provider imports ---
from .providers.openai_provider import OpenAIProvider
from .providers.anthropic_provider import AnthropicProvider
from .providers.gemini_provider import GeminiProvider
from .providers.mistral_provider import MistralProvider
from .providers.alibaba_provider import AlibabaProvider

logger = logging.getLogger("orchestrator")

# Map provider type strings → provider classes
PROVIDER_CLASSES = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "mistral": MistralProvider,
    "alibaba": AlibabaProvider,
}


def _build_auth_provider(cfg: dict):
    """Create an AuthProvider instance from a provider config entry."""
    auth_type = cfg.get("type", "api_key")

    if auth_type == "api_key":
        api_key = cfg.get("_resolved_api_key", "")
        return APIKeyAuthProvider(api_key)

    elif auth_type == "codex_cli":
        auth_path = cfg.get("auth_path")
        return CodexCLIAuthProvider(auth_path)

    elif auth_type == "gemini_cli":
        auth_path = cfg.get("auth_path")
        return GeminiCLIAuthProvider(auth_path)

    else:
        raise ValueError(f"Unknown auth type: {auth_type}")


def _build_providers() -> dict:
    """Build all LLM provider instances from config."""
    provider_configs = get_provider_configs()
    instances = {}

    for name, cfg in provider_configs.items():
        provider_type = cfg.get("provider", "")
        provider_class = PROVIDER_CLASSES.get(provider_type)

        if provider_class is None:
            logger.warning(f"Unknown provider type '{provider_type}' for '{name}', skipping.")
            continue

        try:
            auth = _build_auth_provider(cfg)
            instances[name] = provider_class(
                name=name,
                model=cfg.get("model", ""),
                auth_provider=auth,
                enabled=cfg.get("enabled", True),
            )
            logger.info(f"✓ Loaded provider: {name} ({cfg.get('model')})")
        except Exception as e:
            logger.error(f"✗ Failed to load provider '{name}': {e}")

    return instances


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup / shutdown lifecycle."""
    # Load configuration
    load_config()
    logger.info("Configuration loaded.")

    # Initialize database
    await init_db()
    logger.info("Database initialized.")

    # Build providers and orchestrator
    provider_instances = _build_providers()
    orchestrator = Orchestrator(provider_instances)
    chat.set_orchestrator(orchestrator)
    logger.info(
        f"Orchestrator ready with {len(provider_instances)} providers "
        f"({len(orchestrator.enabled_providers)} enabled)."
    )

    yield  # App is running

    logger.info("Shutting down.")


# --- Create the FastAPI app ---
app = FastAPI(
    title="LLM Orchestrator",
    description="Fan out questions to multiple LLMs and synthesize answers.",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — allow all origins for local network access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API routes
app.include_router(chat.router)
app.include_router(providers.router)
app.include_router(history.router)

# Serve frontend static files
frontend_dir = Path(__file__).resolve().parent.parent.parent / "frontend"
if frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")


# --- Entry point ---
def run():
    """Run the server (for direct invocation)."""
    import uvicorn

    config = get_server_config()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    uvicorn.run(
        "app.main:app",
        host=config.get("host", "0.0.0.0"),
        port=config.get("port", 8080),
        reload=False,
    )


if __name__ == "__main__":
    run()
