"""Integration tests for agent.webhook_server."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
import pytest

from agent.opus_desk import DeskConfig, OpusTradingDesk
from agent.webhook_server import create_server


@pytest.fixture()
def live_server():
    desk = OpusTradingDesk(DeskConfig(starting_equity=10_000.0))
    server = create_server("127.0.0.1", 0, desk=desk, webhook_secret="test-secret")
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}", desk
    server.shutdown()
    server.server_close()


def _http_json(url: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_health_and_status_endpoints(live_server) -> None:
    base_url, _ = live_server
    code, health = _http_json(f"{base_url}/health")
    assert code == 200
    assert health["ok"] is True
    assert health["model"] == "claude-opus-5-6"

    code, status = _http_json(f"{base_url}/status")
    assert code == 200
    assert status["equity"] == 10_000.0


def test_webhook_rejects_bad_secret_and_accepts_valid_packet(live_server) -> None:
    base_url, desk = live_server
    payload = {
        "secret": "wrong-secret",
        "packet_type": "LONG_SETUP",
        "symbol": "ETHUSDT.P",
        "timeframe": "4h",
        "direction": "LONG",
        "score": 87,
        "confluence_aligned": 5,
        "confluence_total": 5,
        "htf_bias": "up",
        "entry": 3420.0,
        "stop": 3360.0,
        "target_1": 3540.0,
        "target_2": 3600.0,
        "rsi": 62.4,
        "adx": 34.8,
        "atr": 48.5,
        "volume_ratio": 2.1,
    }
    code, resp = _http_json(f"{base_url}/webhook", payload)
    assert code == 401
    assert resp["ok"] is False

    payload["secret"] = "test-secret"
    code, resp = _http_json(f"{base_url}/webhook", payload)
    assert code == 200
    assert resp["ok"] is True
    assert resp["action"] == "ENTER_LONG"
    assert "ETHUSDT.P" in desk.positions


def test_webhook_returns_400_on_malformed_packet(live_server) -> None:
    base_url, _ = live_server
    code, resp = _http_json(f"{base_url}/webhook", {"packet_type": "UNKNOWN"})
    assert code == 400
    assert resp["ok"] is False
