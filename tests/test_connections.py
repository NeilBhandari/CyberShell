"""Offline checks for local model routing and public GitHub import."""

import io
import json
import stat
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from cybershell import github, runtime
from cybershell.api import application
from cybershell.models import Settings


@pytest.fixture()
def client(tmp_path):
    with TestClient(
        application(tmp_path / "test.db"),
        base_url="http://127.0.0.1:8717",
        headers={"X-CyberShell": "local"},
    ) as local:
        yield local


def archive(revision="a", unsafe=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.comment = (revision * 40).encode()
        z.writestr(
            "demo-HEAD/cart.py", "def cart(items=[]): return items\n# " + revision
        )
        z.writestr("demo-HEAD/.env", "skip")
        z.writestr("demo-HEAD/config.py", 'API_KEY="dummy-hidden-string"')
        z.writestr("demo-HEAD/.github/workflows/bot.yml", "skip")
        link = zipfile.ZipInfo("demo-HEAD/link.py")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(link, "cart.py")
        if unsafe:
            z.writestr("demo-HEAD/../outside.py", "invalid")
    return buf


def test_github_to_report(client, monkeypatch):
    version = "a"

    def fetch(name):
        assert name == "org/demo"
        return archive(version)

    monkeypatch.setattr(github, "download", fetch)
    data = {"url": "https://github.com/org/demo.git/", "authorized": True}
    url = "/api/projects/github"
    assert client.post(url, json={**data, "authorized": False}).status_code == 422
    project = client.post(url, json=data).json()
    assert project["revision"] == "a" * 40
    key = project["id"]
    assert client.post(url, json=data).json() == project
    view = client.get(f"/api/projects/{key}/source").json()
    assert view["paths"] == ["cart.py", "config.py"]
    assert (
        client.get(f"/api/projects/{key}/source?file=config.py").json()["text"]
        == "[REDACTED]"
    )
    job = client.post("/api/audits", json={"project": key, "mode": "Quick"}).json()[
        "id"
    ]
    assert "Completed" in client.get(f"/api/audits/{job}/events").text
    report = client.get(f"/api/audits/{job}/report").text
    assert "Mutable default" in report and "a" * 40 in report
    assert "dummy-hidden-string" not in report
    version = "b"
    assert client.post(url, json=data).json() == {"id": key, "revision": "b" * 40}
    assert client.get("/api/state").json()["runs"][0]["revision"] == "a" * 40
    assert (
        client.get(f"/api/projects/{key}/source?audit={job}")
        .json()["text"]
        .endswith("# a")
    )
    assert client.get(f"/api/projects/{key}/source").json()["text"].endswith("# b")
    graph = f"/api/projects/{key}/graph"
    historical = client.get(f"{graph}?audit={job}")
    assert historical.json()["matchesAudit"] is True
    assert historical.json()["scope"] != client.get(graph).json()["scope"]
    assert "dummy-hidden-string" not in historical.text
    stale = {
        "project": key,
        "consent": True,
        "sourceRevision": "a" * 40,
        "settingsVersion": client.get("/api/state").json()["settingsVersion"],
    }
    assert client.post("/api/audits", json=stale).status_code == 409


def test_stale_consent_does_not_start_run(client):
    before = client.get("/api/state").json()
    settings = before["settings"]
    settings["parallel"] = 1
    assert (
        client.post(
            "/api/settings",
            json=dict(
                settings,
                configVersion=client.get("/api/state?compact=true").json()[
                    "configVersion"
                ],
            ),
        ).status_code
        == 200
    )
    req = {
        "project": "sample",
        "consent": True,
        "settingsVersion": before["settingsVersion"],
    }
    assert client.post("/api/audits", json=req).status_code == 409
    assert len(client.get("/api/state").json()["runs"]) == len(before["runs"])


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/a/b",
        "https://example.org/a/b",
        "https://token@github.com/org/repo",
        "https://github.com/org/repo/tree/main",
        "https://github.com/org/..",
        "https://github.com/org/a?token=x",
        "https://github.com/a/a%2Fb",
    ],
)
def test_reject_unrecognized_urls_before_download(url, monkeypatch):
    monkeypatch.setattr(github, "download", lambda *a: pytest.fail("Do not fetch"))
    with pytest.raises(ValueError):
        github.fetch(url)


def test_reject_unexpected_paths_and_broken_zip(monkeypatch):
    for data in [archive(unsafe=True), io.BytesIO(b"not zip")]:
        monkeypatch.setattr(github, "download", lambda repo, data=data: data)
        with pytest.raises(ValueError):
            github.fetch("https://github.com/org/demo")


@pytest.mark.parametrize(
    "provider,model", [("ollama", "qwen:7b"), ("lmstudio", "local/model-v1")]
)
def test_local_model_invocation(provider, model, client, monkeypatch):
    monkeypatch.setattr(
        runtime.installations,
        "resolve",
        lambda *a: dict(path="codex", source="PATH", version="1.0.0", id="mock"),
    )
    models = {model: []}
    monkeypatch.setattr(runtime, "local_models", lambda service: models)
    monkeypatch.setattr(
        runtime.docker_runtime.shutil,
        "which",
        lambda name: "codex" if name == "codex" else None,
    )
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda *a, **kw: runtime.subprocess.CompletedProcess(
            [], 0, "codex-cli test", ""
        ),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "excluded")

    class Fake:
        returncode = 0

        def __init__(self, cmd, **kwargs):
            assert "--oss" in cmd and cmd[cmd.index("--local-provider") + 1] == provider
            assert cmd[cmd.index("-m") + 1] == model
            assert "OPENAI_API_KEY" not in kwargs["env"]
            assert Path(kwargs["env"]["CODEX_HOME"]).parent == Path(kwargs["cwd"])
            assert "--ignore-user-config" in cmd
            assert not any("model_provider=" in part for part in cmd)

        def communicate(self, payload, timeout):
            assert b"orbit-api" not in payload
            return json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "type": "agent_message",
                        "text": json.dumps({"strategy": "Ready", "agents": []}),
                    },
                }
            ).encode(), b""

        def poll(self):
            return 0

    monkeypatch.setattr(runtime.subprocess, "Popen", Fake)
    config = Settings(provider=provider, model=model).model_dump()
    assert (
        client.post(
            "/api/settings",
            json=dict(
                config,
                configVersion=client.get("/api/state?compact=true").json()[
                    "configVersion"
                ],
            ),
        ).status_code
        == 200
    )
    assert client.get("/api/state").json()["settings"]["provider"] == provider
    response = client.post(
        "/api/runtime/test", json={"model": model, "provider": provider}
    )
    assert response.json()["model"] == model
    models.clear()
    assert (
        client.post(
            "/api/runtime/test", json={"model": model, "provider": provider}
        ).status_code
        == 400
    )
    assert (
        client.post("/api/settings", json={**config, "provider": "other"}).status_code
        == 422
    )


def test_ollama_catalog_omits_remote_and_embedding_models(monkeypatch):
    from contextlib import contextmanager

    @contextmanager
    def stream(method, url, **kwargs):
        assert url == "http://127.0.0.1:11434/api/tags"
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        yield httpx.Response(
            200,
            json={
                "models": [
                    {"name": "local:latest"},
                    {"name": "text-embed"},
                    {"name": "remote-cloud"},
                    {"name": "alias", "remote_model": "remote"},
                ]
            },
        )

    monkeypatch.setattr(runtime.httpx, "stream", stream)
    assert runtime.local_models("ollama") == {"local:latest": []}
