"""Startup must never change another server's workspace."""

import asyncio
import hashlib
import json
import socket
import subprocess
import sys
import threading

import pytest
from fastapi.testclient import TestClient

import start
from cybershell import __main__ as server
from cybershell import api
from cybershell.api import application
from cybershell.models import ROOT
from cybershell.workspace import exclusive_workspace


def test_second_server_cannot_pause_first_and_can_recover_after_exit(tmp_path):
    location = tmp_path / "workspace" / "state.sqlite"
    first = application(location)
    with TestClient(first, base_url="http://127.0.0.1") as client:
        assert client.get("/api/health").json() == {
            "service": "CyberShell",
            "status": "ready",
        }
        db = first.state.db
        run = db.all("run")[0]
        run["state"] = "Running"
        db.put("run", run["id"], run)
        with (
            pytest.raises(RuntimeError, match="Cannot lock"),
            TestClient(application(location)),
        ):
            pytest.fail("Opened the same workspace twice")
        assert db.get("run", run["id"])["state"] == "Running"
        assert client.get("/api/health", headers={"Host": "other"}).status_code == 403
        db.put(
            "project",
            "sample",
            dict(db.get("project", "sample"), path="old", label="keep"),
        )
    second = application(location)
    with TestClient(second):
        assert second.state.db.get("run", run["id"])["state"] == "Paused"
        assert len(second.state.db.all("run")) == 1
        sample = second.state.db.get("project", "sample")
        assert sample["label"] == "keep" and sample["path"] == str(
            ROOT / "benchmarks/orbit-api"
        )


def test_lock_releases_even_after_abrupt_process_exit(tmp_path):
    path = tmp_path / "db"
    code = """
import os, sys
from cybershell.workspace import exclusive_workspace
with exclusive_workspace(sys.argv[1]):
    print('locked', flush=True)
    sys.stdin.readline()
    os._exit(0)
"""
    with subprocess.Popen(
        [sys.executable, "-c", code, str(path)],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stdin=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            assert child.stdout.readline().strip() == "locked"
            with (
                pytest.raises(RuntimeError, match="Cannot lock"),
                exclusive_workspace(path),
            ):
                pytest.fail("Concurrent owner")
            with exclusive_workspace(tmp_path / "other"):
                pass
        finally:
            child.communicate("\n", timeout=10)
    with exclusive_workspace(path):
        pass


def test_occupied_port_never_opens_database(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    (tmp_path / "web/dist").mkdir(parents=True)
    (tmp_path / "web/dist/index.html").touch()
    database = tmp_path / "db"
    monkeypatch.setenv("CYBERSHELL_DB", str(database))
    with socket.create_server((server.HOST, 0)) as busy, pytest.raises(SystemExit):
        server.main(["--port", str(busy.getsockname()[1])])
    assert "Cannot listen" in capsys.readouterr().err
    assert not database.exists()


def test_missing_assets_and_bad_ports_stop_before_start(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    with pytest.raises(SystemExit):
        server.main([])
    assert "python start.py" in capsys.readouterr().err
    for port in ("0", "-1", "65536"):
        with pytest.raises(SystemExit):
            start.main(["--port", port])


def test_server_stops_workers_before_draining_streams(tmp_path, monkeypatch):
    app = application(tmp_path / "workspace.db")
    stopped = threading.Event()
    with TestClient(
        app, base_url="http://127.0.0.1", headers={"X-CyberShell": "local"}
    ) as client:

        class WaitingEngine:
            def __init__(self, db, run, stop):
                self.stop = stop

            def execute(self):
                if self.stop.wait(5):
                    stopped.set()

        monkeypatch.setattr(api, "Engine", WaitingEngine)
        payload = dict(project="sample", mode="Quick")
        key = client.post("/api/audits", json=payload).json()["id"]
        instance = server.LocalServer(server.uvicorn.Config(app))

        async def drain(self, sockets=None):
            assert stopped.wait(2)
            assert client.get(f"/api/audits/{key}/events").content == b""
            assert client.post("/api/audits", json=payload).status_code == 503

        monkeypatch.setattr(server.uvicorn.Server, "shutdown", drain)
        asyncio.run(instance.shutdown())


def test_digest_uses_platform_independent_case_order(tmp_path):
    expected = hashlib.sha256()
    files = []
    for name in ("Actions.tsx", "actions.css"):
        file = tmp_path / name
        file.write_bytes(b"demo")
        files.append(file)
        expected.update(name.encode() + b"\0" + hashlib.sha256(b"demo").digest())
    assert start.digest(reversed(files), tmp_path) == expected.hexdigest()


def test_web_stamp_detects_source_or_output_changes(tmp_path, monkeypatch):
    web = tmp_path / "web"
    dist = web / "dist"
    dist.mkdir(parents=True)
    (web / "src").mkdir()
    for name, path in (("WEB", web), ("DIST", dist), ("BUILD", dist / ".build.json")):
        monkeypatch.setattr(start, name, path)
    (dist / "index.html").write_text("shell")
    (dist / "app.js").write_text("bundle")
    start.BUILD.write_text("bad json")
    assert not start.built()
    start.BUILD.write_text(
        json.dumps({"inputs": start.inputs(), "assets": start.assets()})
    )
    assert start.built()
    (web / "src/app.tsx").write_text("change")
    assert not start.built()
    (web / "src/app.tsx").unlink()
    assert start.built()
    (dist / "app.js").unlink()
    assert not start.built()


def test_check_never_installs_or_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(start, "PYTHON", tmp_path / "missing")
    monkeypatch.setattr(start, "run", lambda *args: pytest.fail("Unexpected install"))
    monkeypatch.setattr(start, "build_web", lambda: pytest.fail("Unexpected rebuild"))
    with pytest.raises(RuntimeError, match="setup-only"):
        start.main(["--check"])
    with pytest.raises(SystemExit):
        start.main(["--check", "--refresh"])


def test_prepared_web_needs_no_node(tmp_path, monkeypatch):
    monkeypatch.setattr(start, "ROOT", tmp_path)
    monkeypatch.setattr(start, "built", lambda: True)
    monkeypatch.setattr(start, "dependencies", lambda *args: None)
    monkeypatch.setattr(start, "build_web", lambda: pytest.fail("Unexpected rebuild"))
    start.main(["--setup-only"])


def test_missing_node_for_source_build(monkeypatch):
    monkeypatch.setattr(start.shutil, "which", lambda command: None)
    with pytest.raises(RuntimeError, match="Node.js"):
        start.build_web()
