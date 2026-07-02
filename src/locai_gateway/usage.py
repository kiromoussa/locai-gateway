"""Best-effort token usage extraction from OpenAI/Anthropic responses."""
from __future__ import annotations

import json
import re


def from_openai_json(body: dict) -> tuple[int, int]:
    usage = body.get("usage") or {}
    return int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))


def from_anthropic_json(body: dict) -> tuple[int, int]:
    usage = body.get("usage") or {}
    return int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))


_SSE_DATA = re.compile(rb"^data:\s*(.*)$", re.MULTILINE)


def from_openai_sse(buffer: bytes) -> tuple[int, int]:
    """OpenAI streams usage in the final chunk when stream_options.include_usage is set."""
    for raw in reversed(_SSE_DATA.findall(buffer)):
        raw = raw.strip()
        if not raw or raw == b"[DONE]":
            continue
        try:
            chunk = json.loads(raw)
        except ValueError:
            continue
        usage = chunk.get("usage")
        if usage:
            return int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
    return 0, 0


def from_anthropic_sse(buffer: bytes) -> tuple[int, int]:
    """Anthropic emits input_tokens on message_start and output_tokens on message_delta."""
    input_tokens = 0
    output_tokens = 0
    for raw in _SSE_DATA.findall(buffer):
        raw = raw.strip()
        if not raw:
            continue
        try:
            event = json.loads(raw)
        except ValueError:
            continue
        msg = event.get("message") or {}
        usage = event.get("usage") or msg.get("usage")
        if usage:
            input_tokens = usage.get("input_tokens", input_tokens)
            output_tokens = usage.get("output_tokens", output_tokens)
    return int(input_tokens), int(output_tokens)


def estimate_tokens(text: str) -> int:
    """Fallback heuristic (~4 chars/token) when a provider omits usage entirely."""
    return max(1, len(text) // 4)
