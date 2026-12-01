"""LLM layer: chat models, token/cost tracking, a budget cap, and a development cache.

    llm = LLM("dev")                       # or "main", or an exact model name
    reply = await llm.chat(messages, tools=tools)
    llm.usage.cost_usd                     # running total for this LLM object

Two different caches:
- Prompt caching (provider side): repeated request prefixes are billed at the cached-input
  rate. Every call records cached_tokens and cache_write_tokens; costs use the input,
  cached-input, and cache-write prices from config.PRICES, and `cache_savings_usd` is the
  difference from paying full input price.
- Development response cache (disk, .llm_cache/): replies keyed by (model, effort, messages,
  tools). For development reruns only; eval runs on `test` pass `cache=False`. Replies
  served from it cost nothing and are excluded from token totals.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, message_to_dict, messages_from_dict
from langchain_core.tools import BaseTool

from flowmedic.config import LLM_CACHE_DIR, get_settings, price_for, resolve_model

CLAUDE_PREFIX = "claude"
OPENROUTER_PREFIX = "openrouter/"     # e.g. openrouter/deepseek/deepseek-v4.1-flash-1017 (open-weight models)
OPENROUTER_URL = "https://openrouter.ai/api/v1"


class BudgetExceeded(RuntimeError):
    """The dollar cap (FLOWMEDIC_MAX_USD) was reached."""


@dataclass(frozen=True)
class CallUsage:
    """Tokens for one LLM call. input_tokens includes cached and cache-write tokens."""
    model: str
    input_tokens: int
    cached_tokens: int
    cache_write_tokens: int
    output_tokens: int
    cost_usd: float
    no_cache_cost_usd: float   # what the call would have cost with no prompt caching
    from_dev_cache: bool = False


def call_cost(model: str, input_tokens: int, cached: int, written: int, output: int) -> tuple[float, float]:
    """(actual cost, cost without prompt caching) in USD."""
    p = price_for(model)
    fresh = max(0, input_tokens - cached - written)
    actual = (fresh * p.input + cached * p.cached_input + written * p.cache_write + output * p.output) / 1e6
    no_cache = (input_tokens * p.input + output * p.output) / 1e6
    return actual, no_cache


@dataclass
class Usage:
    """Running totals. Each run gets its own Usage; an eval passes a shared `parent` so every
    call is also counted there and the budget is enforced across all (concurrent) runs."""
    max_usd: float | None = None
    calls: list[CallUsage] = field(default_factory=list)
    price_known: bool = True
    parent: "Usage | None" = None

    def child(self) -> "Usage":
        return Usage(max_usd=self.max_usd, parent=self)

    def add(self, call: CallUsage) -> None:
        self.calls.append(call)
        if not call.from_dev_cache:
            self.price_known = self.price_known and price_for(call.model).known
        if self.parent is not None:
            self.parent.add(call)

    def _sum(self, attr: str) -> float:
        return sum(getattr(c, attr) for c in self.calls if not c.from_dev_cache)

    @property
    def cost_usd(self) -> float:
        return self._sum("cost_usd")

    @property
    def cache_savings_usd(self) -> float:
        return self._sum("no_cache_cost_usd") - self._sum("cost_usd")

    def check_budget(self) -> None:
        if self.parent is not None:
            self.parent.check_budget()
        if self.max_usd is not None and self.cost_usd >= self.max_usd:
            raise BudgetExceeded(f"Budget of ${self.max_usd:.2f} reached (spent ${self.cost_usd:.2f}).")

    def to_dict(self) -> dict[str, Any]:
        return {
            "llm_calls": len(self.calls),
            "dev_cache_hits": sum(c.from_dev_cache for c in self.calls),
            "input_tokens": int(self._sum("input_tokens")),
            "cached_tokens": int(self._sum("cached_tokens")),
            "cache_write_tokens": int(self._sum("cache_write_tokens")),
            "output_tokens": int(self._sum("output_tokens")),
            "cost_usd": round(self.cost_usd, 6),
            "cache_savings_usd": round(self.cache_savings_usd, 6),
            "price_known": self.price_known,
        }

    def calls_log(self) -> list[dict[str, Any]]:
        return [asdict(c) for c in self.calls]


def usage_from_reply(model: str, reply: AIMessage) -> CallUsage:
    meta = reply.usage_metadata or {}
    details = meta.get("input_token_details") or {}
    inp, out = int(meta.get("input_tokens", 0)), int(meta.get("output_tokens", 0))
    cached, written = int(details.get("cache_read", 0) or 0), int(details.get("cache_creation", 0) or 0)
    if not written:   # langchain-anthropic reports cache writes per TTL instead (we only use the 5-minute TTL)
        written = int(details.get("ephemeral_5m_input_tokens", 0) or 0) + int(details.get("ephemeral_1h_input_tokens", 0) or 0)
    actual, no_cache = call_cost(model, inp, cached, written, out)
    return CallUsage(model, inp, cached, written, out, actual, no_cache)


def get_chat_model(name: str, reasoning_effort: str | None = None) -> BaseChatModel:
    """A LangChain chat model: Anthropic for `claude*` names (needs ANTHROPIC_API_KEY), OpenRouter for
    `openrouter/<model>` names (needs OPENROUTER_API_KEY), else OpenAI."""
    settings = get_settings()
    effort = reasoning_effort or settings.reasoning_effort
    if name.startswith(CLAUDE_PREFIX):
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set; Claude models are unavailable.")
        from langchain_anthropic import ChatAnthropic
        # top-level automatic prompt caching: the API caches up to the last cacheable block, which
        # fits the append-only request layout ([system][tools][case][history]) used for OpenAI too
        return ChatAnthropic(model=name, api_key=settings.anthropic_api_key, max_tokens=16000, timeout=300,
                             model_kwargs={"cache_control": {"type": "ephemeral"}})
    from langchain_openai import ChatOpenAI
    if name.startswith(OPENROUTER_PREFIX):
        key = os.environ.get("OPENROUTER_API_KEY", "")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set; OpenRouter models are unavailable.")
        # OpenAI-compatible endpoint; the model's own default reasoning settings are used
        return ChatOpenAI(model=name[len(OPENROUTER_PREFIX):], api_key=key, base_url=OPENROUTER_URL,
                          timeout=300, max_retries=3)
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not set (put it in .env).")
    return ChatOpenAI(model=name, api_key=settings.openai_api_key, timeout=300, max_retries=3,
                      reasoning_effort=effort)


def _cache_key(model: str, effort: str, messages: Sequence[BaseMessage], tools: Sequence[BaseTool] | None,
               use_tools: bool) -> str:
    payload = {
        "model": model,
        "effort": effort,
        "messages": [message_to_dict(m) for m in messages],
        "tools": [t.name for t in tools or []],
        "use_tools": use_tools,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class LLM:
    """One model plus usage tracking, budget check, and an optional development cache.

    Prompt caching: callers keep every request in the order
    [static system prompt][fixed tool definitions][case context][appended history],
    and pass the same `tools` on every call of a run (use `use_tools=False` when the step
    must answer in text: the tool definitions stay in the request, `tool_choice` is "none").
    """

    def __init__(self, model: str | None = None, cache: bool = True, usage: Usage | None = None,
                 chat_model: BaseChatModel | None = None, reasoning_effort: str | None = None):
        self.model = resolve_model(model)
        self.cache = cache
        self.reasoning_effort = reasoning_effort or get_settings().reasoning_effort
        self.usage = usage or Usage(max_usd=get_settings().max_usd)
        self._chat = chat_model  # tests inject a fake model here

    @property
    def chat_model(self) -> BaseChatModel:
        if self._chat is None:
            self._chat = get_chat_model(self.model, self.reasoning_effort)
        return self._chat

    async def chat(self, messages: Sequence[BaseMessage], tools: Sequence[BaseTool] | None = None,
                   use_tools: bool = True) -> AIMessage:
        self.usage.check_budget()
        key = _cache_key(self.model, self.reasoning_effort, messages, tools, use_tools)
        path = LLM_CACHE_DIR / f"{key}.json"
        if self.cache and path.exists():
            reply = messages_from_dict([json.loads(path.read_text())])[0]
            self.usage.add(replace(usage_from_reply(self.model, reply), from_dev_cache=True))  # type: ignore[arg-type]
            return reply  # type: ignore[return-value]
        model = self.chat_model
        if tools:
            # same tools on every call (prompt cache); text-only steps forbid calls. langchain-anthropic
            # reads the string "none" as a tool name, so Claude gets the API's explicit form.
            no_call = {"type": "none"} if self.model.startswith(CLAUDE_PREFIX) else "none"
            model = model.bind_tools(list(tools), tool_choice=None if use_tools else no_call)
        reply = await model.ainvoke(list(messages))
        self.usage.add(usage_from_reply(self.model, reply))
        if self.cache:
            LLM_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(message_to_dict(reply)))
        return reply


# ---------------------------------------------------------------- parsing helpers

def text_of(message: BaseMessage) -> str:
    """Plain text of a reply (content may be a string or a list of content blocks)."""
    content = message.content
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)


def extract_json(text: str) -> dict[str, Any]:
    """Parse the first JSON object in text (handles ```json fences and surrounding prose)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON object found in the reply")
        candidate = text[start: end + 1]
    data = json.loads(candidate)
    if not isinstance(data, dict):
        raise ValueError("reply JSON is not an object")
    return data
