"""Short, human-readable titles for runs, derived without a model call.

New runs carry `diagnosis.title` (about 10 words, written by the agent in the same diagnose call).
Older runs fall back to deterministic rules: the first sentence of the root cause, cut at the first
colon or semicolon and clipped at a word boundary; with no diagnosis, the first failing test."""
from __future__ import annotations

import re

TITLE_MAX = 72
HEADLINE_MAX = 110
_BREAKS = ("; ", ": ", ", so ", ", which ", ", because ", " because ", " — ", " – ")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z`(\"])")


def first_sentence(text: str) -> str:
    """The first sentence of a paragraph ("picorv32.v" and "0.5" do not end a sentence)."""
    text = " ".join((text or "").split())
    return _SENTENCE_END.split(text, maxsplit=1)[0] if text else ""


def clip(text: str, limit: int = TITLE_MAX) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:-")
    return cut + "…"


def headline_parts(diagnosis: dict | None) -> tuple[str, str]:
    """(headline, explanation): the root cause's first sentence, split at a natural break when it is
    too long for a headline; everything after the headline becomes the explanation paragraph."""
    text = " ".join(((diagnosis or {}).get("root_cause") or "").split())
    head = first_sentence(text)
    if len(head) > HEADLINE_MAX:
        cuts = [head.index(b) for b in _BREAKS if b in head and 15 <= head.index(b) <= HEADLINE_MAX]
        if cuts:
            cut = min(cuts)
            rest = head[cut:].lstrip(";:,—– ")
            head = head[:cut].rstrip(" ,") + "."
            word = rest.split(" ", 1)[0]
            if word.isalpha() and word.islower():          # "the testbench …" → "The testbench …"; code stays as is
                rest = rest[:1].upper() + rest[1:]
            return head, (rest + " " + text[len(first_sentence(text)):].strip()).strip()
    return head, text[len(head):].strip()


def headline(diagnosis: dict | None) -> str:
    """The root-cause headline (see headline_parts)."""
    return headline_parts(diagnosis)[0]


def short_title(diagnosis: dict | None, failure: dict | None = None, checks: dict | None = None) -> str:
    """The queue title: the agent's own title when present, else a clipped root cause, else the failure."""
    diag = diagnosis or {}
    if str(diag.get("title") or "").strip():
        return clip(str(diag["title"]).strip().rstrip("."))
    head = headline(diag)
    if head:
        for sep in (": ", "; ", " — ", " – "):
            if sep in head and head.index(sep) >= 25:
                head = head[: head.index(sep)]
                break
        return clip(head.rstrip("."))
    if failure:
        return clip(f"{failure['test']} fails: {failure['message']}")
    for name in ("lint", "sim", "synth"):
        part = (checks or {}).get(name) or {}
        if part and not part.get("ok", True):
            return clip(f"{name.capitalize()} fails: {(part.get('summary') or '').splitlines()[0]}")
    return ""
