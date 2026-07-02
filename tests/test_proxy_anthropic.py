import httpx
import respx
from fastapi.testclient import TestClient

from locai_gateway.app import create_app


def test_messages_forwards_with_x_api_key(settings):
    app = create_app(settings)
    client = TestClient(app)

    with respx.mock(assert_all_called=True) as mock:
        route = mock.post("https://api.anthropic.com/v1/messages").mock(
            return_value=httpx.Response(
                200,
                json={
                    "id": "msg_1",
                    "content": [{"type": "text", "text": "hi"}],
                    "usage": {"input_tokens": 7, "output_tokens": 3},
                },
            )
        )
        resp = client.post(
            "/v1/messages",
            headers={"x-api-key": "sk-ant-test", "anthropic-version": "2023-06-01"},
            json={"model": "claude-3-5-haiku-20241022", "messages": [{"role": "user", "content": "hello"}]},
        )

    assert resp.status_code == 200
    assert route.calls[0].request.headers["x-api-key"] == "sk-ant-test"

    stats = client.get("/stats").json()
    assert stats["prompt_tokens"] == 7
    assert stats["completion_tokens"] == 3
