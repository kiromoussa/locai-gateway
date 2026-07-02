import httpx
import respx
from fastapi.testclient import TestClient

from locai_gateway.app import create_app
from locai_gateway.config import VirtualKey


def test_chat_completions_forwards_and_audits(settings):
    app = create_app(settings)
    client = TestClient(app)

    with respx.mock(assert_all_called=True) as mock:
        mock.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": "chatcmpl-1",
                    "choices": [{"message": {"role": "assistant", "content": "hi"}}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 2},
                },
            )
        )
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-test"},
            json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]},
        )

    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == "hi"
    assert "x-locai-session" in resp.headers

    stats = client.get("/stats").json()
    assert stats["prompt_tokens"] == 5
    assert stats["completion_tokens"] == 2
    assert stats["model_invocations"] == 1

    verify = client.get("/audit/verify").json()
    assert verify["chain_intact"] is True


def test_missing_api_key_is_rejected(settings):
    app = create_app(settings)
    client = TestClient(app)
    resp = client.post(
        "/v1/chat/completions",
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert resp.status_code == 401


def test_redaction_block_prevents_upstream_call(settings):
    settings.redact_mode = "block"
    app = create_app(settings)
    client = TestClient(app)

    with respx.mock:
        resp = client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer sk-test"},
            json={
                "model": "gpt-4o-mini",
                "messages": [{"role": "user", "content": "my email is a@b.com"}],
            },
        )
    assert resp.status_code == 403

    events = client.get("/audit/events").json()
    assert events[0]["action_type"] == "REDACTION_BLOCK"


def test_virtual_key_rejects_unknown_key(settings):
    settings.virtual_keys["team-a"] = VirtualKey(id="team-a", upstream_key="sk-real", provider="openai")
    app = create_app(settings)
    client = TestClient(app)

    resp = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer not-a-real-key"},
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert resp.status_code == 401


def test_virtual_key_enforces_allowed_models(settings):
    settings.virtual_keys["team-a"] = VirtualKey(
        id="team-a", upstream_key="sk-real", provider="openai", allowed_models=["gpt-4o-mini"]
    )
    app = create_app(settings)
    client = TestClient(app)

    resp = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer team-a"},
        json={"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert resp.status_code == 403
