"""Project configuration: paths, model names, prices, and budget, loaded from `.env`."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DESIGNS_DIR = ROOT / "designs"
BENCH_DIR = ROOT / "bench"
ANSWERS_DIR = BENCH_DIR / "_answers"
RUNS_DIR = ROOT / "runs"
RESULTS_DIR = ROOT / "results"
TRACES_DIR = ROOT / "traces"
KB_DIR = ROOT / "kb"
DB_PATH = ROOT / "results" / "flowmedic.sqlite"
LLM_CACHE_DIR = ROOT / ".llm_cache"

load_dotenv(ROOT / ".env")

# Model defaults (owner's update, 2026-11-24; see docs/DECISIONS.md). If the main model is
# not available to the key, scripts/list_models.py reports the first available fallback.
MAIN_MODEL_PREFERENCE = ("gpt-6.2-sol", "gpt-6.1-sol", "gpt-5.4")
DEFAULT_MODEL = MAIN_MODEL_PREFERENCE[0]
DEFAULT_DEV_MODEL = "gpt-6-luna"
DEFAULT_EMBED_MODEL = "text-embedding-3-large"   # best embedding model available to the key
DEFAULT_REASONING_EFFORT = "medium"
DEFAULT_MAX_USD = 40.0
DEFAULT_ONESHOT_CONTEXT_TOKENS = 24000   # realistic one-shot context budget (phase 11.2)
CACHE_WRITE_MULTIPLIER = 1.25   # cache writes cost 1.25x the input rate


@dataclass(frozen=True)
class Price:
    """USD per 1M tokens."""
    input: float
    cached_input: float   # cache read
    cache_write: float    # tokens written to the prompt cache
    output: float
    known: bool = True    # False = placeholder, so the cost is only an estimate


def _price(inp: float, cached: float, out: float, write: float | None = None) -> Price:
    return Price(inp, cached, write if write is not None else inp * CACHE_WRITE_MULTIPLIER, out)


# Standard tier, short context (<=272K input), from developers.openai.com/api/docs/pricing
# (read 2026-11-24). Check that page before quoting numbers. Unlisted models use
# UNKNOWN_PRICE, which is deliberately high so the budget cap stays conservative.
PRICES: dict[str, Price] = {
    "gpt-6.2-sol": _price(2.00, 0.10, 10.00, write=2.50),
    "gpt-6.1-sol": _price(2.00, 0.10, 10.00, write=2.50),
    "gpt-6-sol": _price(2.00, 0.20, 10.00, write=2.50),
    "gpt-6-luna": _price(0.10, 0.01, 0.50, write=0.125),
    "gpt-5.4": _price(2.50, 0.25, 15.00),
    "gpt-5.4-mini": _price(0.75, 0.075, 4.50),
    "text-embedding-3-large": _price(0.13, 0.0, 0.0),
    # Anthropic (optional, phase 10): Claude API first-party rates; cache write = 1.25x input (5-min TTL)
    "claude-sonnet-5-5": _price(2.00, 0.10, 10.00, write=2.50),
    # OpenRouter (optional, phase 10), open-weight model; prices from openrouter.ai/api/v1/models
    # (read 2026-11-24), no cache-write premium
    "openrouter/deepseek/deepseek-v4.1-flash-1017": _price(0.03, 0.001, 0.20, write=0.03),
    "text-embedding-3-small": _price(0.02, 0.0, 0.0),
}
UNKNOWN_PRICE = Price(5.00, 5.00, 6.25, 25.00, known=False)


def price_for(model: str) -> Price:
    return PRICES.get(model, UNKNOWN_PRICE)


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    anthropic_api_key: str
    model: str
    dev_model: str
    embed_model: str
    max_usd: float
    reasoning_effort: str
    oneshot_context_tokens: int
    user: str = ""          # FLOWMEDIC_USER: optional display name for the review UI and audit log


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def resolve_model(name: str | None) -> str:
    """'main' / 'dev' (or None = dev) map to the configured models; anything else is used as is."""
    settings = get_settings()
    if name in (None, "", "dev"):
        return settings.dev_model
    if name == "main":
        return settings.model
    return name


def get_settings() -> Settings:
    """Read settings from the environment (re-read on every call so tests can override)."""
    try:
        max_usd = float(_env("FLOWMEDIC_MAX_USD", str(DEFAULT_MAX_USD)))
    except ValueError as exc:
        raise ValueError("FLOWMEDIC_MAX_USD must be a number, e.g. 40") from exc
    return Settings(
        openai_api_key=_env("OPENAI_API_KEY"),
        anthropic_api_key=_env("ANTHROPIC_API_KEY"),
        model=_env("FLOWMEDIC_MODEL", DEFAULT_MODEL),
        dev_model=_env("FLOWMEDIC_DEV_MODEL", DEFAULT_DEV_MODEL),
        embed_model=_env("FLOWMEDIC_EMBED_MODEL", DEFAULT_EMBED_MODEL),
        max_usd=max_usd,
        reasoning_effort=_env("FLOWMEDIC_REASONING_EFFORT", DEFAULT_REASONING_EFFORT),
        oneshot_context_tokens=int(_env("FLOWMEDIC_ONESHOT_CONTEXT_TOKENS", str(DEFAULT_ONESHOT_CONTEXT_TOKENS))),
        user=_env("FLOWMEDIC_USER"),
    )
