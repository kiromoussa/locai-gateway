# LocAI Gateway

**A self-hosted governance proxy for LLM agents.** Drop it in front of any
OpenAI- or Anthropic-compatible traffic — cloud or local — and get session
boundaries, PII/secret redaction, and a tamper-evident, hash-chained audit
trail. No code changes: swap a base URL.

[![CI](https://github.com/kiromoussa/locai-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/kiromoussa/locai-gateway/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Built and open-sourced by [LocAI](https://uselocai.com) — a sovereign AI
governance platform for regulated industries. This gateway is
the free, self-hostable piece of that story: the thing every team running
LLM agents needs, regardless of whether they ever touch LocAI's enterprise
product.

## Why this exists

Every agent framework (LangChain, CrewAI, AutoGen, or a raw API client) talks
straight to a provider. That means: no record of what an agent actually did,
no bound on how much context/cost a runaway session can rack up, and no
enforced check that a prompt didn't just leak a customer's SSN to a third
party. LocAI Gateway is the missing layer in between — and because it's a
reverse proxy, adopting it costs you one environment variable, not a
rewrite.

## Quickstart

```bash
docker compose up
```

Then point your agent at the gateway instead of the provider directly:

```bash
export OPENAI_BASE_URL=http://localhost:8787/v1
export ANTHROPIC_BASE_URL=http://localhost:8787/v1
```

Your code — LangChain, the OpenAI SDK, the Anthropic SDK, curl, whatever —
keeps sending its real API key exactly as before. The gateway forwards it
upstream after applying governance; it never has to become your key
custodian unless you want it to (see [Virtual keys](#virtual-keys)).

```bash
curl http://localhost:8787/v1/chat/completions \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]}'
```

Without Docker:

```bash
pip install -e ".[dev]"
locai-gateway serve
```

## What it does

- **Drop-in proxy** — OpenAI-compatible (`/v1/chat/completions`, `/v1/completions`)
  and Anthropic-compatible (`/v1/messages`) endpoints, streaming and
  non-streaming. Point the upstream at `api.openai.com`, `api.anthropic.com`,
  or your own local server (Ollama, vLLM, LM Studio — anything
  OpenAI/Anthropic-compatible) via `.env`.
- **Tamper-evident audit trail** — every request is appended to a SHA-256
  hash chain (`event_hash = SHA256(prev_hash || payload)`). Deleting,
  reordering, or editing any past event breaks the chain, and
  `locai-gateway verify` (or `GET /audit/verify`) proves it.
- **Session boundaries** — tag requests with `X-LocAI-Session` (or let the
  gateway generate one) and set `LOCAI_GATEWAY_MAX_TURNS` /
  `LOCAI_GATEWAY_MAX_SESSION_TOKENS`. When a session crosses the limit, the
  response carries `X-LocAI-Session-Boundary: reached` and the crossing is
  audited — a signal your orchestrator can use to start a fresh session
  instead of letting context (and cost) balloon unbounded.
- **PII/secret redaction** — a built-in regex net for SSNs, credit cards,
  emails, phone numbers, and API-key-shaped strings, in `mask` or `block`
  mode. It's a safety net, not a PII platform — see
  [Swapping in a stronger scanner](#swapping-in-a-stronger-scanner) to wire
  in something heavier.
- **Virtual keys (optional)** — map a gateway-issued key to a real upstream
  key plus a policy (allowed models, requests/minute, redact mode), so you
  can hand out scoped keys without exposing the real one. Off by default —
  bring-your-own-key passthrough needs zero configuration.
- **Token accounting** — every invocation's prompt/completion tokens are
  parsed from the provider's own usage field (or estimated when a provider
  omits it) and exposed via `GET /stats`.

## What it deliberately doesn't do

This is a governance proxy, not a full LLM gateway. It doesn't do
multi-provider load balancing, semantic caching, or automatic retries/fallback
— [LiteLLM](https://github.com/BerriAI/litellm) and
[Portkey](https://github.com/Portkey-AI/gateway) already do that well, and
we'd rather compose with them than duplicate them (run LocAI Gateway in
front of a LiteLLM proxy if you want both). It also doesn't do RBAC, JIT
credentials, or a default-deny action firewall for tool-calling agents —
that's the harder problem LocAI's enterprise product solves for regulated
deployments, deliberately kept out of this repo.

## Configuration

All configuration is environment variables (see `.env.example`); nothing
requires a config file.

| Variable | Default | Purpose |
|---|---|---|
| `LOCAI_GATEWAY_DB` | `locai_gateway.db` | SQLite path for the audit chain |
| `LOCAI_GATEWAY_OPENAI_UPSTREAM` | `https://api.openai.com` | Where OpenAI-shaped requests are forwarded |
| `LOCAI_GATEWAY_ANTHROPIC_UPSTREAM` | `https://api.anthropic.com` | Where Anthropic-shaped requests are forwarded |
| `LOCAI_GATEWAY_REDACT_MODE` | `off` | `off` \| `mask` \| `block` |
| `LOCAI_GATEWAY_MAX_TURNS` | `0` (unlimited) | Turns per session before a boundary is flagged |
| `LOCAI_GATEWAY_MAX_SESSION_TOKENS` | `0` (unlimited) | Tokens per session before a boundary is flagged |
| `LOCAI_GATEWAY_HOST` / `LOCAI_GATEWAY_PORT` | `0.0.0.0` / `8787` | Bind address |
| `LOCAI_GATEWAY_CONFIG` | unset | Path to a `config.yaml` for virtual keys |

## Virtual keys

See `config.example.yaml`. Copy it, fill in real upstream keys, and set
`LOCAI_GATEWAY_CONFIG=./config.yaml`. Clients then authenticate to the
gateway using the virtual key's id; the gateway swaps in the real upstream
key before forwarding and enforces that key's `allowed_models` and `rpm`.

## Swapping in a stronger scanner

The built-in redactor (`locai_gateway/redact.py`) is intentionally simple —
a handful of regexes, no ML, no external calls. For production PII/PHI
detection, replace `redact.scan()` with a call to
[Presidio](https://github.com/microsoft/presidio),
[LLM Guard](https://github.com/protectai/llm-guard), or
[Guardrails AI](https://github.com/guardrails-ai/guardrails) — the function
signature (`text in, matched types + redacted text out`) is the seam to
implement against.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /v1/chat/completions`, `/v1/completions` | OpenAI-compatible proxy |
| `POST /v1/messages` | Anthropic-compatible proxy |
| `GET /audit/verify` | Recompute and verify the hash chain |
| `GET /audit/events?limit=N` | Recent audit events |
| `GET /stats` | Aggregate token/session counts |
| `GET /healthz` | Liveness check |

## Development

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT — see [LICENSE](LICENSE). Use it, fork it, ship it inside your own
product.
