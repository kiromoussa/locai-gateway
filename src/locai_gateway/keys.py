"""Key resolution — bring-your-own-key passthrough by default, virtual keys opt-in.

Default (zero config): the client's own Authorization / x-api-key header is
forwarded straight to the upstream provider. Governance (audit, sessions,
redaction) still applies — you don't have to hand LocAI Gateway your real key
to get the audit trail.

Opt-in (config.yaml): map a gateway-issued key to a real upstream key plus a
per-key policy (allowed models, requests/minute, redact mode).
"""
from __future__ import annotations

import hashlib
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from locai_gateway.config import Settings, VirtualKey


class RateLimitExceeded(Exception):
    pass


class ModelNotAllowed(Exception):
    pass


@dataclass
class ResolvedAuth:
    key_id: str
    upstream_key: str
    redact_mode: str
    allowed_models: list[str]


def key_fingerprint(raw_key: str) -> str:
    """Short, non-reversible identifier for audit logs — never store raw keys."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:12]


class KeyRegistry:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._hits: dict[str, deque] = defaultdict(deque)

    def resolve(self, raw_key: str) -> ResolvedAuth:
        if self._settings.virtual_keys_enabled:
            vk = self._settings.virtual_keys.get(raw_key)
            if vk is None:
                raise KeyError("Unknown virtual key.")
            return ResolvedAuth(
                key_id=vk.id,
                upstream_key=vk.upstream_key,
                redact_mode=vk.redact_mode or self._settings.redact_mode,
                allowed_models=vk.allowed_models,
            )
        return ResolvedAuth(
            key_id=key_fingerprint(raw_key),
            upstream_key=raw_key,
            redact_mode=self._settings.redact_mode,
            allowed_models=[],
        )

    def check_rate_limit(self, key_id: str, rpm: int) -> None:
        if not rpm:
            return
        now = time.time()
        window = self._hits[key_id]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= rpm:
            raise RateLimitExceeded(f"Rate limit exceeded: {rpm} req/min.")
        window.append(now)

    def check_model_allowed(self, resolved: ResolvedAuth, model: str) -> None:
        if resolved.allowed_models and model not in resolved.allowed_models:
            raise ModelNotAllowed(f"Model '{model}' not permitted for this key.")

    def rpm_for(self, key_id: str) -> int:
        if self._settings.virtual_keys_enabled:
            vk = self._settings.virtual_keys.get(key_id)
            return vk.rpm if vk else 0
        return 0
