"""Configuration — env vars first, optional config.yaml for virtual keys."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import yaml


def _env_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class VirtualKey:
    id: str
    upstream_key: str
    provider: str = "openai"  # openai | anthropic
    allowed_models: list[str] = field(default_factory=list)
    rpm: int = 0  # 0 = unlimited
    redact_mode: str | None = None  # overrides global redact_mode when set


@dataclass
class Settings:
    db_path: str = "locai_gateway.db"
    openai_upstream: str = "https://api.openai.com"
    anthropic_upstream: str = "https://api.anthropic.com"
    redact_mode: str = "off"  # off | mask | block
    max_turns_per_session: int = 0  # 0 = unlimited
    max_tokens_per_session: int = 0  # 0 = unlimited
    host: str = "0.0.0.0"
    port: int = 8787
    virtual_keys: dict[str, VirtualKey] = field(default_factory=dict)

    @property
    def virtual_keys_enabled(self) -> bool:
        return bool(self.virtual_keys)


def load_settings(config_path: str | None = None) -> Settings:
    s = Settings(
        db_path=os.environ.get("LOCAI_GATEWAY_DB", "locai_gateway.db"),
        openai_upstream=os.environ.get("LOCAI_GATEWAY_OPENAI_UPSTREAM", "https://api.openai.com"),
        anthropic_upstream=os.environ.get("LOCAI_GATEWAY_ANTHROPIC_UPSTREAM", "https://api.anthropic.com"),
        redact_mode=os.environ.get("LOCAI_GATEWAY_REDACT_MODE", "off"),
        max_turns_per_session=int(os.environ.get("LOCAI_GATEWAY_MAX_TURNS", "0")),
        max_tokens_per_session=int(os.environ.get("LOCAI_GATEWAY_MAX_SESSION_TOKENS", "0")),
        host=os.environ.get("LOCAI_GATEWAY_HOST", "0.0.0.0"),
        port=int(os.environ.get("LOCAI_GATEWAY_PORT", "8787")),
    )

    config_path = config_path or os.environ.get("LOCAI_GATEWAY_CONFIG")
    if config_path and os.path.exists(config_path):
        with open(config_path) as f:
            raw = yaml.safe_load(f) or {}
        for key_id, kv in (raw.get("virtual_keys") or {}).items():
            s.virtual_keys[key_id] = VirtualKey(
                id=key_id,
                upstream_key=kv["upstream_key"],
                provider=kv.get("provider", "openai"),
                allowed_models=kv.get("allowed_models", []),
                rpm=kv.get("rpm", 0),
                redact_mode=kv.get("redact_mode"),
            )
    return s
