"""LocAI Gateway — the single service boundary for governed LLM traffic.

POST /v1/chat/completions and /v1/messages implement the canonical flow:
  1. resolve the caller's key (passthrough BYOK, or a configured virtual key)
  2. enforce per-key rate limit + allowed-model policy
  3. redact/block PII & secrets in the outbound prompt (configurable)
  4. track session turns/tokens against configured boundaries
  5. forward to the real upstream provider (cloud or local)
  6. append a tamper-evident audit event (+ token usage) — streaming or not
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from locai_gateway import redact, usage
from locai_gateway.audit import AuditChain
from locai_gateway.config import Settings, load_settings
from locai_gateway.keys import KeyRegistry, ModelNotAllowed, RateLimitExceeded

SESSION_HEADER = "x-locai-session"
BOUNDARY_HEADER = "x-locai-session-boundary"

PROVIDERS = {
    "openai": {
        "path": "/v1/chat/completions",
        "auth_style": "bearer",
        "usage_json": usage.from_openai_json,
        "usage_sse": usage.from_openai_sse,
    },
    "anthropic": {
        "path": "/v1/messages",
        "auth_style": "x-api-key",
        "usage_json": usage.from_anthropic_json,
        "usage_sse": usage.from_anthropic_sse,
    },
}


def _extract_key(request: Request, auth_style: str) -> str:
    if auth_style == "bearer":
        auth = request.headers.get("authorization", "")
        return auth[7:] if auth.lower().startswith("bearer ") else auth
    return request.headers.get("x-api-key", "")


def _forward_headers(request: Request, auth_style: str, upstream_key: str) -> dict[str, str]:
    headers = {"content-type": "application/json"}
    if auth_style == "bearer":
        headers["authorization"] = f"Bearer {upstream_key}"
    else:
        headers["x-api-key"] = upstream_key
        av = request.headers.get("anthropic-version")
        headers["anthropic-version"] = av or "2023-06-01"
    return headers


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    http = httpx.AsyncClient(timeout=120.0)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await http.aclose()

    app = FastAPI(title="LocAI Gateway", version="0.1.0", lifespan=lifespan)

    audit = AuditChain(settings.db_path)
    sessions = audit.session_store()
    keys = KeyRegistry(settings)

    app.state.settings = settings
    app.state.audit = audit
    app.state.sessions = sessions
    app.state.keys = keys
    app.state.http = http

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/audit/verify")
    def audit_verify() -> dict:
        return audit.verify()

    @app.get("/audit/events")
    def audit_events(limit: int = 50) -> list:
        return audit.recent(limit)

    @app.get("/stats")
    def stats() -> dict:
        return audit.stats()

    async def _proxy(request: Request, provider: str) -> JSONResponse | StreamingResponse:
        cfg = PROVIDERS[provider]
        upstream_base = (
            settings.openai_upstream if provider == "openai" else settings.anthropic_upstream
        )

        raw_key = _extract_key(request, cfg["auth_style"])
        if not raw_key:
            raise HTTPException(status_code=401, detail="Missing API key.")
        try:
            resolved = keys.resolve(raw_key)
        except KeyError:
            raise HTTPException(status_code=401, detail="Unknown API key.")

        body = await request.json()
        model = body.get("model", "")
        stream = bool(body.get("stream", False))
        session_id = request.headers.get(SESSION_HEADER) or str(uuid.uuid4())

        try:
            keys.check_model_allowed(resolved, model)
            keys.check_rate_limit(resolved.key_id, keys.rpm_for(resolved.key_id))
        except ModelNotAllowed as e:
            audit.record(
                action_type="POLICY_DECISION", session_id=session_id, key_id=resolved.key_id,
                provider=provider, model=model, policy_decision="deny",
                detail={"reason": str(e)},
            )
            raise HTTPException(status_code=403, detail=str(e))
        except RateLimitExceeded as e:
            audit.record(
                action_type="POLICY_DECISION", session_id=session_id, key_id=resolved.key_id,
                provider=provider, model=model, policy_decision="deny",
                detail={"reason": str(e)},
            )
            raise HTTPException(status_code=429, detail=str(e))

        messages = body.get("messages")
        matched_types: list[str] = []
        if isinstance(messages, list):
            body["messages"], matched_types, blocked = redact.redact_messages(
                messages, resolved.redact_mode
            )
        elif isinstance(body.get("prompt"), str):
            new_text, matched_types, blocked = redact.apply(body["prompt"], resolved.redact_mode)
            body["prompt"] = new_text
        else:
            blocked = False

        if blocked:
            audit.record(
                action_type="REDACTION_BLOCK", session_id=session_id, key_id=resolved.key_id,
                provider=provider, model=model, policy_decision="deny",
                detail={"matched_types": matched_types},
            )
            raise HTTPException(
                status_code=403,
                detail=f"Request blocked: matched sensitive pattern(s) {matched_types}.",
            )
        if matched_types:
            audit.record(
                action_type="REDACTION_APPLIED", session_id=session_id, key_id=resolved.key_id,
                provider=provider, model=model, policy_decision="allow",
                detail={"matched_types": matched_types},
            )

        if provider == "openai" and stream:
            body.setdefault("stream_options", {})["include_usage"] = True

        url = upstream_base.rstrip("/") + cfg["path"]
        headers = _forward_headers(request, cfg["auth_style"], resolved.upstream_key)

        max_turns = settings.max_turns_per_session
        max_tokens = settings.max_tokens_per_session

        if not stream:
            resp = await http.post(url, headers=headers, json=body)
            resp_json = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            if resp.status_code < 400:
                pt, ct = cfg["usage_json"](resp_json)
                sess_state = sessions.touch(session_id, pt + ct, max_turns, max_tokens)
                audit.record(
                    action_type="MODEL_INVOCATION", session_id=session_id, key_id=resolved.key_id,
                    provider=provider, model=model, prompt_tokens=pt, completion_tokens=ct,
                    policy_decision="allow",
                    detail={"streaming": False, "session_boundary": sess_state.boundary_reached},
                )
                out_headers = {SESSION_HEADER: session_id}
                if sess_state.boundary_reached:
                    out_headers[BOUNDARY_HEADER] = "reached"
                return JSONResponse(content=resp_json, status_code=resp.status_code, headers=out_headers)
            return JSONResponse(content=resp_json or {"error": resp.text}, status_code=resp.status_code)

        req = http.build_request("POST", url, headers=headers, json=body)
        upstream_resp = await http.send(req, stream=True)

        async def gen():
            buffer = bytearray()
            try:
                async for chunk in upstream_resp.aiter_bytes():
                    buffer.extend(chunk)
                    yield chunk
            finally:
                await upstream_resp.aclose()
            if upstream_resp.status_code < 400:
                pt, ct = cfg["usage_sse"](bytes(buffer))
                if pt == 0 and ct == 0:
                    ct = usage.estimate_tokens(buffer.decode("utf-8", errors="ignore"))
                sess_state = sessions.touch(session_id, pt + ct, max_turns, max_tokens)
                audit.record(
                    action_type="MODEL_INVOCATION", session_id=session_id, key_id=resolved.key_id,
                    provider=provider, model=model, prompt_tokens=pt, completion_tokens=ct,
                    policy_decision="allow",
                    detail={
                        "streaming": True,
                        "session_boundary": sess_state.boundary_reached,
                        "estimated_tokens": pt == 0 and ct > 0,
                    },
                )

        out_headers = {SESSION_HEADER: session_id}
        return StreamingResponse(
            gen(),
            status_code=upstream_resp.status_code,
            media_type=upstream_resp.headers.get("content-type", "text/event-stream"),
            headers=out_headers,
        )

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        return await _proxy(request, "openai")

    @app.post("/v1/completions")
    async def completions(request: Request):
        return await _proxy(request, "openai")

    @app.post("/v1/messages")
    async def messages(request: Request):
        return await _proxy(request, "anthropic")

    return app


app = create_app()
