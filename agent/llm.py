"""Claude API wrapper: web research and structured (JSON) outputs, with cost tracking.

Uses server-side refusal fallbacks (beta) so a rare refusal is retried on a fallback
model inside the same call. Remove `betas`/`fallbacks` below to turn that off.
"""
from __future__ import annotations

from pathlib import Path

from typing import TypeVar

import anthropic
from pydantic import BaseModel

from . import db
from .config import load_config, secret
from .log import get_logger

log = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        secret("ANTHROPIC_API_KEY")  # fail early with a friendly message
        _client = anthropic.Anthropic(max_retries=4, timeout=600.0)
    return _client


def _record_cost(resp, purpose: str, video_id: str | None) -> float:
    cfg = load_config().costs
    u = resp.usage
    tokens_in = (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) \
        + (getattr(u, "cache_read_input_tokens", 0) or 0)
    usd = tokens_in / 1e6 * cfg.claude_input_per_mtok + (u.output_tokens or 0) / 1e6 * cfg.claude_output_per_mtok
    searches = 0
    stu = getattr(u, "server_tool_use", None)
    if stu is not None:
        searches = getattr(stu, "web_search_requests", 0) or 0
    usd += searches / 1000 * cfg.web_search_per_1k
    db.add_cost("claude", usd, units=tokens_in + (u.output_tokens or 0), unit_label="tokens",
                video_id=video_id, note=f"{purpose}; searches={searches}")
    log.info("Claude %s: in=%d out=%d searches=%d cost=$%.4f", purpose, tokens_in, u.output_tokens, searches, usd)
    return usd


def _check_stop(resp, purpose: str) -> None:
    if resp.stop_reason == "refusal":
        cat = getattr(getattr(resp, "stop_details", None), "category", None)
        raise RuntimeError(f"Claude declined the {purpose} request (category={cat}).")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError(f"Claude {purpose} response was cut off (max_tokens).")


def research(prompt: str, system: str, purpose: str, video_id: str | None = None) -> str:
    """Run a web-search-enabled request and return the final text (notes with source URLs)."""
    cfg = load_config().ai
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": int(cfg.max_web_searches)}]
    messages = [{"role": "user", "content": prompt}]
    resp = None
    for _ in range(5):  # resume paused server-tool turns, capped
        resp = client().beta.messages.create(
            model=cfg.model,
            max_tokens=16000,
            system=system,
            messages=messages,
            tools=tools,
            output_config={"effort": cfg.research_effort},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        _record_cost(resp, purpose, video_id)
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    assert resp is not None
    if resp.stop_reason == "pause_turn":
        raise RuntimeError("Research step still paused after 5 resumes.")
    _check_stop(resp, purpose)
    # Collect the text, appending any cited URLs so the writer can reference sources.
    parts: list[str] = []
    urls: list[str] = []
    for block in resp.content:
        if block.type == "text":
            parts.append(block.text)
            for cit in getattr(block, "citations", None) or []:
                url = getattr(cit, "url", None)
                if url and url not in urls:
                    urls.append(url)
    text = "".join(parts).strip()
    if urls:
        text += "\n\nCITED SOURCES:\n" + "\n".join(f"- {u}" for u in urls)
    return text


def _content(prompt: str, images: list | None):
    """Plain text, or text followed by labelled JPEG images [(label, path), ...]."""
    if not images:
        return prompt
    import base64
    blocks: list[dict] = [{"type": "text", "text": prompt}]
    for label, path in images:
        blocks.append({"type": "text", "text": label})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                   "data": base64.b64encode(Path(path).read_bytes()).decode()}})
    return blocks


def structured(prompt: str, system: str, schema: type[T], purpose: str,
               video_id: str | None = None, effort: str | None = None, images: list | None = None) -> T:
    """Ask Claude for JSON that matches a Pydantic model. `images`: optional [(label, jpeg_path), ...]."""
    cfg = load_config().ai
    resp = client().beta.messages.parse(
        model=cfg.model,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": _content(prompt, images)}],
        output_format=schema,
        output_config={"effort": effort or cfg.writing_effort},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    _record_cost(resp, purpose, video_id)
    _check_stop(resp, purpose)
    if resp.parsed_output is None:
        raise RuntimeError(f"Claude {purpose}: no structured output returned.")
    return resp.parsed_output
