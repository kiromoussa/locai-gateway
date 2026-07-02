# Architecture

```
            ┌────────────────────┐
  Agent →   │   LocAI Gateway    │   →   Upstream provider
 (LangChain,│                    │       (OpenAI, Anthropic,
  CrewAI,   │  1. resolve key    │        Ollama, vLLM, ...)
  raw SDK)  │  2. rate/model     │
            │     policy check   │
            │  3. redact/block   │
            │  4. session touch  │
            │  5. forward        │
            │  6. audit + usage  │
            └────────────────────┘
                      │
                 locai_gateway.db
              (SHA-256 hash chain)
```

## Request lifecycle (`src/locai_gateway/app.py`)

1. **Key resolution** (`keys.py`) — the caller's `Authorization` /
   `x-api-key` header is either forwarded as-is (bring-your-own-key
   passthrough, the default) or resolved against a configured virtual key
   that maps to a real upstream key + policy.
2. **Policy checks** — per-key `allowed_models` and `rpm` (in-memory sliding
   window) are enforced before anything is redacted or forwarded. Denials
   are audited as `POLICY_DECISION` events.
3. **Redaction** (`redact.py`) — outbound `messages`/`prompt` content is
   scanned against a small regex set. `mask` rewrites matches in place;
   `block` refuses the request (`REDACTION_BLOCK` audit event) before any
   upstream call is made — the raw, unredacted text is never logged, only
   the matched pattern *types*.
4. **Session tracking** (`sessions.py`) — an `X-LocAI-Session` header (or a
   generated UUID) accumulates turn count and token usage in a `sessions`
   table. Crossing `LOCAI_GATEWAY_MAX_TURNS` / `LOCAI_GATEWAY_MAX_SESSION_TOKENS`
   sets a sticky `boundary_reached` flag, surfaced to the caller via the
   `X-LocAI-Session-Boundary` response header.
5. **Forwarding** — an `httpx.AsyncClient` streams the request to the
   configured upstream. For streaming responses, bytes are teed to the
   client immediately (no added latency) while also buffered server-side to
   extract usage after the stream closes.
6. **Audit** (`audit.py`) — every policy decision and model invocation is
   appended to a SQLite-backed, hash-chained log:
   `event_hash = SHA256(prev_hash || canonical_json(fields))`. Any
   insertion, deletion, or mutation of a past row breaks the chain from that
   point forward, which `AuditChain.verify()` detects deterministically.

## Why SQLite, not Postgres

This is meant to run as a single lightweight sidecar next to whatever's
generating the traffic — `docker compose up` and done. SQLite with an
in-process lock is enough for that; a single gateway instance is expected to
be the single writer. If you need to run multiple gateway replicas behind a
load balancer sharing one audit chain, point `LOCAI_GATEWAY_DB` at a
network filesystem is *not* the answer — that's a fork point (swap
`audit.py`'s SQLite calls for Postgres + `pg_advisory_xact_lock`, the same
pattern LocAI's own enterprise audit service uses) rather than something
this repo tries to solve generically.

## Extension points

- `redact.scan()` — swap in Presidio/LLM Guard/Guardrails AI for real PII/PHI
  detection (see README).
- `PROVIDERS` dict in `app.py` — add another OpenAI-compatible-shaped
  provider by adding an entry with its usage-parsing functions.
- `keys.KeyRegistry` — the natural place to add per-key budgets or
  provider-side spend caps if you need them.
