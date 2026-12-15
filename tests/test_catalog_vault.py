"""Fixture-only credential and provider checks. Never open a user's actual vault."""

import io
import json
import subprocess
import sys
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from cybershell import catalog, cloud, runtime, vault
from cybershell.api import application
from cybershell.models import Settings


class Ring:
    def __init__(self):
        self.items = {}

    def set_password(self, target, user, key):
        self.items[target, user] = key

    def get_password(self, target, user):
        return self.items.get((target, user))

    def delete_password(self, target, user):
        del self.items[target, user]


@pytest.fixture
def app(tmp_path, monkeypatch):
    ring = Ring()
    monkeypatch.setattr(vault, "backend", lambda: ("Test vault", ring))
    monkeypatch.setattr(vault, "directory", tmp_path)
    monkeypatch.setattr(cloud, "_session", {})
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(cloud, "catalog", lambda *args: {"sample": ["low", "high"]})
    with TestClient(
        application(tmp_path / "state.sqlite"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as client:
        yield client, ring


def test_save_replace_forget_and_restart(app):
    c, ring = app
    path = "/api/keys/anthropic"
    dummy = "TEST-credential-only"
    assert c.post(path, json=dict(key=dummy)).is_success and not ring.items
    cloud._session.clear()
    assert not cloud.resolve("anthropic")[0]
    for key in [dummy, dummy + "-new"]:
        result = c.post(path, json=dict(key=key, persist=True))
        assert result.is_success and dummy not in result.text
        cloud._session.clear()
        assert cloud.resolve("anthropic")[0] == key
        assert list(ring.items.values()) == [key]
        health = c.get("/api/runtime?provider=anthropic")
        assert health.json()["credential"]["source"] == "Saved"
        assert dummy not in health.text and dummy not in c.get("/api/state").text
        assert dummy not in str(list(c.app.state.db.db.iterdump()))
    assert c.post(path, json=dict(key=None, forget=True)).is_success
    cloud._session.clear()
    assert not ring.items and not cloud.resolve("anthropic")[0]


def test_locked_vault_no_persistence_or_silent_account_switch(app, monkeypatch):
    c, _ = app

    def unavailable():
        raise OSError("internal details")

    monkeypatch.setattr(vault, "backend", unavailable)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "environment-test-value")
    assert cloud.resolve("anthropic")[0] is None
    path = "/api/keys/anthropic"
    secret = "test-only-secret"
    result = c.post(path, json=dict(key=secret, persist=True))
    assert (
        result.status_code == 409
        and secret not in result.text
        and "internal details" not in result.text
    )
    assert "anthropic" not in cloud._session
    assert c.post(path, json=dict(key=secret, persist="true")).status_code == 400
    assert c.post(path, json=dict(key=secret)).is_success
    assert cloud.resolve("anthropic", inspect_storage=False)[0] == secret


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DPAPI integration")
def test_windows_encrypted_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "directory", tmp_path)
    value = "dummy-local-test-value"
    vault.write("anthropic", value)
    path = next(tmp_path.glob("*.dpapi"))
    assert value.encode() not in path.read_bytes()
    assert vault.read("anthropic")[1] == value
    assert not vault.read("xai")[1]
    vault.write("anthropic", None)
    assert not path.exists()


def test_future_models_pagination_and_strength(monkeypatch):
    future = "gpt-99.1-test"
    entry = {
        "model": future,
        "supportedReasoningEfforts": [{"reasoningEffort": "future_level"}],
        "defaultReasoningEffort": "future_level",
    }
    replies = [
        dict(id=1, result={}),
        dict(
            id=2,
            result=dict(data=[dict(model="hidden", hidden=True)], nextCursor="next"),
        ),
        dict(id=3, result=dict(data=[entry, dict(model="plain")])),
    ]
    proc = MagicMock()
    proc.__enter__.return_value = proc
    proc.stdin = io.BytesIO()
    proc.stdout = io.BytesIO(b"".join(json.dumps(v).encode() + b"\n" for v in replies))
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: proc)
    result = catalog.discover(".", {})
    assert (
        json.loads(proc.stdin.getvalue().splitlines()[-1])["params"]["cursor"] == "next"
    )
    assert result["models"] == {future: ["future_level"], "plain": []}
    cfg = Settings(model=future, effort="future_level")
    health = dict(result, provider="chatgpt", authenticated=True)
    runtime.validate(health, cfg.model, cfg.effort)
    runtime.validate(health, "plain", "default")
    with pytest.raises(runtime.Blocked):
        runtime.validate(health, future, "low")


def test_provider_efforts_and_pagination(monkeypatch):
    calls = []

    def request(provider, path, *args, **kwargs):
        calls.append(path)
        data = [
            {
                "id": "sample-" + str(len(calls)),
                "capabilities": {
                    "effort": {"high": {"supported": False}, "new": {"supported": True}}
                },
            }
        ]
        return dict(data=data, has_more=len(calls) == 1, last_id="test/1")

    monkeypatch.setattr(cloud, "request", request)
    assert cloud.catalog("anthropic", "fake") == {
        "sample-1": ["new"],
        "sample-2": ["new"],
    }
    assert calls == ["/models", "/models?after_id=test%2F1"]
    assert cloud.levels("xai", dict(supported_reasoning_efforts=["low", "deep"])) == [
        "low",
        "deep",
    ]
    assert cloud.levels("openrouter", {}) == []


@pytest.mark.parametrize(
    "provider,field,expected",
    [
        ("anthropic", "output_config", {"effort": "high"}),
        ("openrouter", "reasoning", {"effort": "high"}),
        ("xai", "reasoning_effort", "high"),
    ],
)
def test_effort_reaches_model(monkeypatch, provider, field, expected):
    from cybershell.models import Plan

    def request(provider, endpoint, timeout, body, stop, *, key):
        assert body[field] == expected
        reply = json.dumps(dict(strategy="ok", agents=[]))
        return {
            "content": [{"type": "text", "text": reply}],
            "choices": [{"message": {"content": reply}}],
        }

    monkeypatch.setattr(cloud, "request", request)
    result, _ = cloud.invoke(
        provider, "demo", "test", Plan, 5, lambda: False, key="dummy", effort="high"
    )
    assert result["strategy"] == "ok"
