# Contributing

Bug reports, feature requests, and PRs are welcome.

## Setup

```bash
git clone https://github.com/kiromoussa/locai-gateway
cd locai-gateway
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Guidelines

- Keep the core dependency-light. This proxy is meant to `docker compose up`
  in seconds — if a feature needs a heavy dependency (a full PII/NLP model, a
  message queue, etc.), it belongs behind an extension point
  (`ARCHITECTURE.md` → "Extension points"), not in `pyproject.toml`.
- New endpoints or providers should follow the existing pattern in `app.py`'s
  `PROVIDERS` dict rather than introducing a parallel code path.
- Add a test for new behavior — `tests/` mocks the upstream provider with
  `respx`, so nothing here needs a real API key to test.
- Open an issue before starting on anything nontrivial (multi-provider
  load balancing, caching, etc.) so we can agree on scope — see the README's
  "What it deliberately doesn't do" for why some things are intentionally
  out of scope.

## Code style

Plain, direct Python. No premature abstractions — this is a small, readable
proxy, and it should stay that way.
