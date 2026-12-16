"""Verify the exact configuration and connection approved at dispatch time."""

from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from cybershell import api, cloud, installations
from cybershell.models import Settings
from cybershell.runtime import Blocked, Codex


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud, "_session", {})
    monkeypatch.setattr(Codex, "invoke", lambda *a: pytest.fail("Unexpected dispatch"))
    with TestClient(
        api.application(tmp_path / "state.sqlite"),
        base_url="http://127.0.0.1",
        headers={"X-CyberShell": "local"},
    ) as c:
        yield c


def state(c):
    return c.get("/api/state").json()


def test_stale_tab_cannot_overwrite_newer_budget(client):
    initial = state(client)
    original = initial["settings"]
    old = dict(original, configVersion=initial["configVersion"])
    assert client.post("/api/settings", json=original).status_code == 422
    assert client.post("/api/settings", json=dict(old, calls=2)).is_success
    assert client.post("/api/settings", json=dict(old, retries=1)).status_code == 409
    updated = state(client)
    assert updated["settings"]["calls"] == 2
    assert updated["settings"]["retries"] == 0
    assert client.post(
        "/api/settings",
        json=dict(
            updated["settings"], retries=1, configVersion=updated["configVersion"]
        ),
    ).is_success
    assert state(client)["settings"]["calls"] == 2


def test_save_rechecks_version_after_slow_validation(client, monkeypatch):
    initial = state(client)

    def concurrent(*a, **kwargs):
        client.app.state.db.put("config", "active", dict(initial["settings"], calls=2))
        return {}

    monkeypatch.setattr(api, "status", concurrent)
    monkeypatch.setattr(api, "selected_cli", lambda *a: None)
    monkeypatch.setattr(api, "model_options", lambda *a: {})
    monkeypatch.setattr(api, "validate", lambda *a: None)
    attempt = dict(
        initial["settings"], model="another", configVersion=initial["configVersion"]
    )
    assert client.post("/api/settings", json=attempt).status_code == 409
    assert state(client)["settings"]["calls"] == 2


@pytest.mark.parametrize(
    ("provider", "secondary", "service"),
    [
        ("openrouter", None, "openrouter"),
        ("claude_cli", None, "anthropic"),
        ("chatgpt", "xai", "xai"),
        ("openrouter", "claude_cli", "anthropic"),
    ],
)
def test_connection_change_invalidates_fix_and_audit(
    client, provider, secondary, service
):
    config = Settings(
        provider=provider,
        model="fixture",
        secondary={"provider": secondary, "model": "other"} if secondary else None,
    )
    client.app.state.db.put("config", "active", config.model_dump())
    before = state(client)
    parent = before["runs"][0]
    issue = next(
        f["id"] for f in parent["findings"] if f["title"] == "Mutable default argument"
    )
    assert client.post(
        "/api/keys/" + service, json={"key": "dummy-session-A"}
    ).is_success
    after = state(client)
    assert after["settingsVersion"] != before["settingsVersion"]
    assert after["configVersion"] == before["configVersion"]
    stale = dict(consent=True, settingsVersion=before["settingsVersion"])
    assert (
        client.post("/api/audits", json=dict(stale, project="sample")).status_code
        == 409
    )
    assert (
        client.post(
            "/api/audits/" + parent["id"] + "/fix/" + issue, json=stale
        ).status_code
        == 409
    )
    assert len(state(client)["runs"]) == 1
    assert "dummy-session-A" not in str(after)


def test_installed_cli_change_expires_approval_without_probing(
    client, tmp_path, monkeypatch
):
    binary = tmp_path / "codex.exe"
    binary.write_bytes(b"fixture")
    binary.chmod(0o755)
    monkeypatch.setenv("CYBERSHELL_CODEX_CLI", str(binary))
    monkeypatch.setattr(
        installations, "probe", lambda *a: pytest.fail("Unexpected CLI probe")
    )
    before = state(client)
    binary.write_bytes(b"updated fixture")
    after = state(client)
    assert before["settingsVersion"] != after["settingsVersion"]
    assert before["benchmarkVersion"] != after["benchmarkVersion"]
    assert before["configVersion"] == after["configVersion"]
    stale = dict(
        project="sample",
        mode="Standard",
        consent=True,
        settingsVersion=before["settingsVersion"],
    )
    assert client.post("/api/audits", json=stale).status_code == 409
    assert len(state(client)["runs"]) == 1


def test_cli_switch_refreshes_benchmark_approval(client, monkeypatch):
    before = state(client)
    monkeypatch.setattr(
        installations,
        "inventory",
        lambda *a, **kw: dict(locked=False, choices=[dict(id="a" * 64)]),
    )
    assert client.post(
        "/api/installations", json=dict(tool="codex", pin="a" * 64)
    ).is_success
    after = state(client)
    assert before["settingsVersion"] != after["settingsVersion"]
    stale = dict(
        project="sample",
        mode="Standard",
        consent=True,
        benchmark=True,
        settingsVersion=before["benchmarkVersion"],
    )
    assert client.post("/api/audits", json=stale).status_code == 409
    assert len(state(client)["runs"]) == 1


def test_resume_needs_fresh_consent_after_rotation(client, monkeypatch):
    client.app.state.db.put(
        "config",
        "active",
        Settings(provider="openrouter", model="fixture").model_dump(),
    )
    runtime = Mock(side_effect=Blocked("Simulated interruption"))
    monkeypatch.setattr(Codex, "invoke", runtime)
    job = client.post(
        "/api/audits",
        json=dict(
            project="sample",
            consent=True,
            settingsVersion=state(client)["settingsVersion"],
        ),
    ).json()
    path = "/api/audits/" + job["id"]
    client.get(path + "/events")
    assert runtime.call_count == 1
    assert not state(client)["runs"][0]["resumeConsent"]
    for i in (1, 2):
        assert client.post(
            "/api/keys/openrouter", json={"key": f"dummy-value-{i}"}
        ).is_success
        token = client.get("/api/state?compact=true&focus=" + job["id"]).json()["runs"][
            0
        ]["resumeConsent"]
        assert token
        if i == 1:
            stale = token
    for data in ({}, {"connectionConsent": stale}):
        assert client.post(path + "/resume", json=data).status_code == 409
    assert runtime.call_count == 1
    assert client.post(path + "/resume", json={"connectionConsent": token}).is_success
    client.get(path + "/events")
    assert runtime.call_count == 2
    assert not state(client)["runs"][0]["resumeConsent"]


def test_session_restart_expires_confirmations(tmp_path):
    def open_app():
        return TestClient(api.application(tmp_path / "db"), base_url="http://127.0.0.1")

    with open_app() as c:
        before = state(c)
    with open_app() as c:
        after = state(c)
    assert before["configVersion"] == after["configVersion"]
    assert before["settingsVersion"] != after["settingsVersion"]
