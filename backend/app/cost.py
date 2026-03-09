"""
Token counting and cost estimation utilities.
"""

from __future__ import annotations

from .config import get_cost_config


def count_tokens_openai(text: str, model: str = "gpt-4o") -> int:
    """Count tokens for OpenAI models using tiktoken."""
    try:
        import tiktoken

        try:
            encoding = tiktoken.encoding_for_model(model)
        except KeyError:
            encoding = tiktoken.get_encoding("cl100k_base")
        return len(encoding.encode(text))
    except ImportError:
        # Fallback if tiktoken is not available (e.g. on ARM)
        return count_tokens_approx(text)


def count_tokens_approx(text: str) -> int:
    """Approximate token count using the ~4 chars per token heuristic."""
    return max(1, len(text) // 4)


def get_model_pricing(provider_name: str) -> dict[str, float] | None:
    """Get pricing for a provider from config.

    Returns dict with 'input' and 'output' keys (USD per 1M tokens),
    or None if no pricing data is available.
    """
    pricing = get_cost_config()
    return pricing.get(provider_name)


def estimate_query_cost(
    prompt: str,
    provider_names: list[str],
    estimated_output_tokens: int = 500,
) -> dict[str, float]:
    """Estimate total cost for a query across multiple providers.

    Returns a dict with per-provider costs and a 'total' key.
    """
    costs: dict[str, float] = {}
    total = 0.0

    for name in provider_names:
        pricing = get_model_pricing(name)
        if pricing:
            input_tokens = count_tokens_approx(prompt)
            cost = (
                input_tokens * pricing["input"] / 1_000_000
                + estimated_output_tokens * pricing["output"] / 1_000_000
            )
            costs[name] = round(cost, 6)
            total += cost

    # Add cost for the orchestrator synthesis call
    # (roughly: all responses concatenated as input + one output)
    costs["total_responders"] = round(total, 6)
    costs["total"] = round(total, 6)

    return costs
