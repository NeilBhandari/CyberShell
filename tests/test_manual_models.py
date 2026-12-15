"""Manual model tests use only synthetic replies."""

import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from cybershell import api, runtime
from cybershell.models import Settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    def status(provider, **kwargs):
        return dict(
            provider=provider,
            installed=True,
            authenticated=True,
            reachable=True,
            models={"gpt-6-luna": ["low", "medium"]},
        )

    monkeypatch.setattr(runtime, "status", status)
    monkeypatch.setattr(api, "status", status)
    monkeypatch.setattr(runtime, "codex_cli", lambda: ("mock-codex", "Desktop app"))
    with TestClient(
        api.application(tmp_path / "test.db"),
        base_url="http://127.0.0.1:8717",
        headers={"X-CyberShell": "local"},
    ) as c:
        yield c


def test_desktop_and_explicit_cli_precedence(tmp_path, monkeypatch):
    desktop = tmp_path / "app.exe"
    override = tmp_path / "other.exe"
    for binary in [desktop, override]:
        binary.touch()
    monkeypatch.setattr(runtime.shutil, "which", lambda binary: "from-path")
    monkeypatch.setenv("CODEX_APP_RUNTIME_CLI_PATH", str(desktop))
    monkeypatch.delenv("CYBERSHELL_CODEX_CLI", raising=False)
    assert runtime.codex_cli() == (str(desktop), "Desktop app")
    monkeypatch.setenv("CYBERSHELL_CODEX_CLI", str(override))
    assert runtime.codex_cli() == (str(override), "Override")
    monkeypatch.setenv("CYBERSHELL_CODEX_CLI", "relative.exe")
    assert runtime.codex_cli()[0] is None
    monkeypatch.delenv("CYBERSHELL_CODEX_CLI")
    monkeypatch.delenv("CODEX_APP_RUNTIME_CLI_PATH")
    assert runtime.codex_cli() == ("from-path", "PATH")


def test_unlisted_model_exact_test_and_use(client, monkeypatch):
    payloads = []

    class Fake:
        returncode = 0

        def __init__(self, cmd, **kwargs):
            assert cmd[0] == "mock-codex"
            assert cmd[cmd.index("-m") + 1] == "example/unlisted-v2"
            assert 'model_reasoning_effort="low"' in cmd
            assert 'forced_login_method="chatgpt"' in cmd

        def communicate(self, payload, timeout):
            payloads.append(payload)
            return json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "type": "agent_message",
                        "text": json.dumps(dict(strategy="Ready", agents=[])),
                    },
                }
            ).encode(), b""

        def poll(self):
            return 0

    monkeypatch.setattr(subprocess, "Popen", Fake)
    req = {"provider": "chatgpt", "model": "example/unlisted-v2", "effort": "low"}
    test = "/api/runtime/test"
    assert client.post(test, json=req).status_code == 400
    assert client.post("/api/settings", json=req).status_code == 400 and not payloads
    result = client.post(test, json=dict(req, manual=True))
    assert result.is_success and len(payloads) == 1
    assert b"Connection check" in payloads[0] and b"orbit-api" not in payloads[0]
    assert client.get("/api/state").json()["settings"]["model"] == "gpt-6-luna"
    health = client.get("/api/runtime").json()
    assert health["models"][req["model"]] == ["low"] and health["manual"] == [
        req["model"]
    ]
    assert (
        client.post("/api/settings", json=dict(req, effort="high")).status_code == 400
    )
    assert client.post("/api/settings", json=req).is_success
    db = client.app.state.db
    runtime.Codex(db).invoke(
        "Orchestrator", {"paths": ["cart.py"]}, db.settings(), lambda: False
    )
    assert len(payloads) == 2 and b"cart.py" in payloads[1]
    assert (
        req["model"]
        not in client.get("/api/runtime?provider=anthropic").json()["models"]
    )


def test_invalid_or_failed_tests_do_not_register(client, monkeypatch):
    url = "/api/runtime/test"

    def fail(*args, **kwargs):
        raise OSError("not available")

    monkeypatch.setattr(subprocess, "Popen", fail)
    assert client.post(url, json={"model": "--help", "manual": True}).status_code == 422
    assert (
        client.post(url, json={"model": "unknown", "manual": True}).status_code == 400
    )
    assert (
        client.post(
            url, json={"provider": "ollama", "model": "unknown-cloud", "manual": True}
        ).status_code
        == 400
    )
    assert not client.get("/api/runtime").json().get("manual")
    assert client.app.state.db.settings() == Settings()


def test_unknown_model_requires_auth_and_only_unlisted_overrides(client):
    with pytest.raises(runtime.Blocked):
        runtime.validate(
            {"provider": "chatgpt", "models": {}, "authenticated": False},
            "new",
            "low",
            probing=True,
        )
    db = client.app.state.db
    db.put("manual_models", "chatgpt", {"gpt-6-luna": ["future"]})
    health = client.get("/api/runtime").json()
    assert health["models"]["gpt-6-luna"] == ["low", "medium"]
    with pytest.raises(runtime.Blocked):
        runtime.validate(health, "gpt-6-luna", "future", probing=True)


def test_cloud_manual_model_when_listing_unavailable(client, monkeypatch):
    def offline(provider, **kwargs):
        return dict(
            provider=provider,
            installed=True,
            authenticated=True,
            reachable=False,
            models={},
        )

    monkeypatch.setattr(runtime, "status", offline)
    monkeypatch.setattr(api, "status", offline)
    monkeypatch.setattr(runtime.cloud, "resolve", lambda *args, **kwargs: ("dummy", {}))

    def invoke(provider, model, prompt, *args, **kwargs):
        assert model == "example/alias" and kwargs["effort"] == "default"
        return {"strategy": "Ready", "agents": []}, {}

    monkeypatch.setattr(runtime.cloud, "invoke", invoke)
    req = dict(provider="openrouter", model="example/alias", effort="default")
    assert client.post("/api/runtime/test", json=dict(req, manual=True)).is_success
    health = client.get("/api/runtime?provider=openrouter").json()
    assert health["manual"] == [req["model"]] and not health["reachable"]
    assert client.post("/api/settings", json=req).is_success
    monkeypatch.setattr(runtime.cloud, "_session", {})
    assert client.post("/api/keys/openrouter", json={"key": "dummy-rotated"}).is_success
    assert not client.get("/api/runtime?provider=openrouter").json().get("manual")
