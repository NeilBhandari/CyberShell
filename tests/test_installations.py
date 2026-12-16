"""Offline CLI inventory and provider isolation tests."""

import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from cybershell import api, runtime
from cybershell import installations as cli
from cybershell.models import Settings
from cybershell.store import Store


def binary(parent, name):
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / (name + ".exe")
    path.touch()
    path.chmod(0o755)
    return path.resolve()


@pytest.fixture
def versions(tmp_path, monkeypatch):
    paths = {
        name: [
            binary(tmp_path / folder, name)
            for folder in ("desktop", "other", "preview")
        ]
        for name in cli.TOOLS
    }
    for name in paths:
        monkeypatch.delenv("CYBERSHELL_" + name.upper() + "_CLI", raising=False)
    monkeypatch.setattr(
        cli,
        "candidates",
        lambda tool: zip(paths[tool], ("Desktop app", "PATH", "User install", "Extra")),
    )
    versions = {
        path: version
        for group in paths.values()
        for path, version in zip(group, ("0.9.2", "0.10.1", "0.10.1-rc.2"))
    }
    monkeypatch.setattr(cli, "probe", versions.get)
    return paths


@pytest.mark.parametrize("tool", cli.TOOLS)
def test_highest_version_and_explicit_override(versions, tool, monkeypatch):
    desktop, other, preview = versions[tool]
    assert cli.resolve(tool)["path"] == str(other)
    assert cli.version_key("1.0.0-rc.10") > cli.version_key("1.0.0-rc.2")
    assert cli.version_key("1.0.0-rc.10") < cli.version_key("1.0.0+local")
    name = "CYBERSHELL_" + tool.upper() + "_CLI"
    monkeypatch.setenv(name, str(desktop))
    assert cli.resolve(tool)["path"] == str(desktop)
    monkeypatch.setenv(name, "relative")
    assert not cli.resolve(tool)["path"]


@pytest.mark.parametrize("tool", cli.TOOLS)
def test_settings_pin_persists_and_fails_closed(versions, tool, tmp_path):
    path = tmp_path / "test.sqlite"

    def client():
        return TestClient(
            api.application(path),
            base_url="http://127.0.0.1:8717",
            headers={"X-CyberShell": "local"},
        )

    url = "/api/installations"
    with client() as c:
        state = c.get(url).json()[tool]
        assert state["selected"]["version"] == "0.10.1"
        assert (
            c.post(url, json=dict(tool=tool, pin=str(versions[tool][0]))).status_code
            == 422
        )
        assert c.post(url, json=dict(tool=tool, pin="0" * 64)).status_code == 409
        pin = state["choices"][-1]["id"]
        assert (
            c.post(url, json=dict(tool=tool, pin=pin)).json()[tool]["selected"][
                "version"
            ]
            == "0.9.2"
        )
    with client() as c:
        assert c.get(url).json()[tool]["pin"] == pin
        db = c.app.state.db
        for provider in (
            ["claude_cli"] if tool == "claude" else ["chatgpt", "ollama", "lmstudio"]
        ):
            assert runtime.selected_cli(provider, db)["id"] == pin
        assert not runtime.selected_cli("anthropic", db)["path"]
        versions[tool].pop(0)
        assert c.get(url).json()[tool]["selected"] is None
        assert not cli.resolve(tool, db)["path"]
        assert (
            c.post(url, json=dict(tool=tool, pin="")).json()[tool]["selected"][
                "version"
            ]
            == "0.10.1"
        )


def test_probe_timeout_duplicate_and_import_exclusion(versions, monkeypatch):
    desktop, other, preview = versions["codex"]
    versions["codex"][:] = [desktop, desktop, other, preview]
    calls = []

    def probe(path):
        calls.append(path)
        if path == desktop:
            raise subprocess.TimeoutExpired("codex", 4)
        return "0.10.1"

    monkeypatch.setattr(cli, "probe", probe)
    store = Store(":memory:")
    store.put("project", "project", dict(path=str(other.parent)))
    assert cli.resolve("codex", store)["path"] == str(preview)
    assert calls == [desktop, preview]
    store.db.close()


def test_version_only_probe(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")

    def run(cmd, **kwargs):
        assert cmd == [str(tmp_path), "--version"]
        assert "ANTHROPIC_API_KEY" not in kwargs["env"] and kwargs["timeout"] <= 5
        return subprocess.CompletedProcess(cmd, 0, "2.10.1 (Claude Code)\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert cli.probe(tmp_path) == "2.10.1"


def test_cli_manual_model_scope():
    db = Store(":memory:")
    db.put("manual_models", "chatgpt", {"test": ["high"]})
    db.put("manual_scope", "chatgpt", "old")
    health = dict(provider="chatgpt", models={}, authenticated=True, cliId="new")
    assert not runtime.model_options(health, db)["models"]
    assert runtime.model_options(dict(health, cliId="old"), db)["manual"] == ["test"]
    db.db.close()


def test_claude_cli_opt_in(versions, monkeypatch):
    secret = "mock-secret-only"
    monkeypatch.setattr(runtime.docker_runtime.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        runtime.cloud,
        "resolve",
        lambda name, **kw: (
            (secret, {"source": "Session"}) if name == "anthropic" else pytest.fail()
        ),
    )
    monkeypatch.setattr(
        runtime.cloud, "catalog", lambda name, key, stop: {"example-model": ["high"]}
    )
    monkeypatch.setattr(
        runtime.cloud, "invoke", lambda *a, **kw: pytest.fail("No direct API fallback")
    )
    output = {"strategy": "Ready", "agents": []}

    def invoke(cmd, tmp, env, prompt, stop):
        assert cmd[0] == str(versions["claude"][1]) and "--bare" in cmd
        assert cmd[cmd.index("--tools") + 1] == "" and "--strict-mcp-config" in cmd
        assert cmd[cmd.index("--model") + 1] == "example-model"
        assert cmd[cmd.index("--effort") + 1] == "high"
        assert env["ANTHROPIC_API_KEY"] == secret and env["CLAUDE_CONFIG_DIR"] == tmp
        assert secret not in " ".join(cmd) and secret not in prompt
        return (
            json.dumps(
                dict(
                    subtype="success",
                    structured_output=output,
                    usage={"cache_read_input_tokens": 12},
                )
            ).encode(),
            b"",
            0,
        )

    monkeypatch.setattr(runtime, "run_cli", invoke)
    settings = Settings(provider="claude_cli", model="example-model", effort="high")

    def call():
        return runtime.Codex(probe=True).invoke(
            "Orchestrator", {}, settings, lambda: False
        )

    assert call() == (
        output,
        {"cached_input_tokens": 12, "cliVersion": "0.10.1", "cliSource": "PATH"},
    )
    output["strategy"] = secret
    with pytest.raises(runtime.Blocked):
        call()
