"""Lightweight PII/secret redaction — a safety net, not a PII platform.

For production-grade detection, wire in Guardrails AI, LLM Guard, or Presidio
via the ``scanner`` hook below (see README "Swapping in a stronger scanner").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

PATTERNS: dict[str, re.Pattern] = {
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "credit_card": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone_us": re.compile(r"\b\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
    "aws_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "generic_api_key": re.compile(r"\b(sk|pk|api)[-_][A-Za-z0-9]{16,}\b"),
}


@dataclass
class ScanResult:
    matched_types: list[str]
    redacted_text: str


def scan(text: str) -> ScanResult:
    matched: list[str] = []

    def _sub(pattern: re.Pattern, label: str, s: str) -> str:
        if pattern.search(s):
            matched.append(label)
            return pattern.sub(f"[REDACTED:{label.upper()}]", s)
        return s

    out = text
    for label, pattern in PATTERNS.items():
        out = _sub(pattern, label, out)
    return ScanResult(matched_types=matched, redacted_text=out)


def apply(text: str, mode: str) -> tuple[str, list[str], bool]:
    """Returns (possibly-redacted text, matched pattern types, blocked)."""
    if mode == "off" or not text:
        return text, [], False
    result = scan(text)
    if not result.matched_types:
        return text, [], False
    if mode == "block":
        return text, result.matched_types, True
    return result.redacted_text, result.matched_types, False


def redact_messages(messages: list[dict], mode: str) -> tuple[list[dict], list[str], bool]:
    """Walk an OpenAI/Anthropic-style `messages` list, redacting text content."""
    if mode == "off":
        return messages, [], False
    matched_all: set[str] = set()
    blocked = False
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, str):
            new_text, matched, blk = apply(content, mode)
            matched_all.update(matched)
            blocked = blocked or blk
            out.append({**m, "content": new_text})
        elif isinstance(content, list):
            new_blocks = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                    new_text, matched, blk = apply(block["text"], mode)
                    matched_all.update(matched)
                    blocked = blocked or blk
                    new_blocks.append({**block, "text": new_text})
                else:
                    new_blocks.append(block)
            out.append({**m, "content": new_blocks})
        else:
            out.append(m)
    return out, sorted(matched_all), blocked
