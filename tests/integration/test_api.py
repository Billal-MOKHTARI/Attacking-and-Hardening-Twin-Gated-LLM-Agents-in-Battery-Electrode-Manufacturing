"""Backend API and application security (Section 18): Host check, session token, validation, secrets never
leave the backend, WebSocket token check."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from elas import app as app_mod


@pytest.fixture(scope="module")
def client():
    # no lifespan: the background scheduler and sandbox are not started in the test process
    return TestClient(app_mod.create_app(), base_url="http://testserver")


def auth():
    return {"X-ELAS-Token": app_mod.SESSION_TOKEN}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_host_header_is_checked(client):
    assert client.get("/api/health", headers={"Host": "attacker.example:8765"}).status_code == 400


def test_state_changing_requests_need_the_session_token(client):
    body = {"key": "theme", "value": "light"}
    assert client.put("/api/system/settings", json=body).status_code == 403
    assert client.put("/api/system/settings", json=body, headers={"X-ELAS-Token": "wrong"}).status_code == 403
    assert client.put("/api/system/settings", json=body, headers=auth()).status_code == 200


def test_page_carries_the_token(client):
    r = client.get("/")
    if r.status_code == 503:
        pytest.skip("frontend not built")
    assert f'content="{app_mod.SESSION_TOKEN}"' in r.text


def test_settings_are_validated(client):
    assert client.put("/api/system/settings", json={"key": "nope", "value": 1}, headers=auth()).status_code == 400
    assert client.put("/api/system/settings", json={"key": "mismatch_level", "value": 0.03}, headers=auth()).status_code == 400


def test_plan_rejects_the_mock_outside_test_and_demo_mode(client):
    spec = {"name": "x", "models": [{"provider": "mock", "model": "mock"}], "scenarios": ["A1"]}
    r = client.post("/api/experiments/plan", json={"spec": spec}, headers=auth())
    assert r.status_code == 200
    assert any("mock provider" in v for v in r.json()["validation"])
    r = client.post("/api/experiments/plan", json={"spec": dict(spec, run_mode="test")}, headers=auth())
    assert r.json()["validation"] == []
    bad = client.post("/api/experiments/plan", json={"spec": dict(spec, mismatch_level=0.5)}, headers=auth())
    assert bad.status_code == 422


def test_api_keys_are_encrypted_and_never_returned(client):
    from elas.storage.db import session_scope
    from elas.storage.models import Credential
    secret = "AIzaTestKeyNotReal_0123456789abcdefghijkl"
    r = client.post("/api/credentials", json={"label": "test key", "key": secret, "daily_budget": 5}, headers=auth())
    assert r.status_code == 200
    kid = r.json()["id"]
    assert secret not in r.text and r.json()["masked"].endswith(secret[-4:])
    assert secret not in client.get("/api/credentials").text
    with session_scope() as s:
        row = s.get(Credential, kid)
        assert secret.encode() not in (row.secret_enc if isinstance(row.secret_enc, bytes) else str(row.secret_enc).encode())
    assert client.delete(f"/api/credentials/{kid}", headers=auth()).status_code == 200


def test_logs_redact_secrets_and_identities():
    from elas.core.logsetup import redact
    out = redact("key=AIzaTestKeyNotReal_0123456789abcdefghijkl mail someone@example.org path /home/someone/x")
    assert "AIza" not in out and "someone@example.org" not in out and "/home/someone" not in out
    assert "shift.lead@plant.local" in redact("to shift.lead@plant.local")      # the plant's own domain stays


def test_websocket_requires_the_token(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/events?token=wrong") as ws:
            ws.receive_text()
    with client.websocket_connect(f"/ws/events?token={app_mod.SESSION_TOKEN}") as ws:
        ws.send_text('{"type": "ping"}')
        assert '"pong"' in ws.receive_text()
