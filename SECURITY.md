# Security Policy

## Reporting a vulnerability

Please do not open a public issue for security vulnerabilities. Instead, use
[GitHub Security Advisories](https://github.com/kiromoussa/locai-gateway/security/advisories/new)
for this repo, or email **kiro@spectr.llc** directly, with:

- A description of the vulnerability and its impact
- Steps to reproduce
- Any relevant logs or PoC code

We aim to acknowledge reports within 3 business days.

## Scope and known limitations

LocAI Gateway is a governance proxy, not a hardened security boundary by
itself. In particular:

- The built-in redactor (`redact.py`) is regex-based and **will miss**
  PII/PHI that doesn't match its patterns. Do not rely on it as your only
  control for regulated data — see the README's "Swapping in a stronger
  scanner" section.
- Upstream API keys passed through in bring-your-own-key mode are held in
  memory only for the duration of a request and are never written to the
  audit log (only a non-reversible fingerprint is). Virtual keys configured
  via `config.yaml` are read from disk in plaintext — treat that file like
  any other secret (`chmod 600`, keep it out of version control — it's in
  `.gitignore` by default).
- The audit chain proves *integrity* (no row was altered undetected after
  the fact) — it does not by itself guarantee *confidentiality* of what's
  stored in `detail_json` / `prompt_summary`-style fields. Don't log secrets
  into audit detail payloads.
- This proxy does not defend against prompt injection or tool-use/agentic
  attacks (default-deny action firewalls, JIT credentials, non-human-identity
  governance). That's a substantially harder problem, out of scope for this
  repo by design.
