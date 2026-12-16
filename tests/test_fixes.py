import hashlib
import io
import json
import subprocess
import zipfile
from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient

from cybershell import delivery
from cybershell.api import application
from cybershell.runtime import Blocked, Codex
from cybershell.snapshot import digest


@pytest.fixture
def server_lifetime():
    with ExitStack() as stack:
        yield stack


@pytest.fixture
def client(tmp_path, server_lifetime):
    return server_lifetime.enter_context(
        TestClient(
            application(tmp_path / "db"),
            base_url="http://127.0.0.1:8717",
            headers={"x-cybershell": "local"},
        )
    )


def state(c):
    return c.get("/api/state").json()


def launch(c, title="Mutable default argument", **kwargs):
    data = state(c)
    r = next(r for r in data["runs"] if r["mode"] == "Quick")
    f = next(i for i in r["findings"] if i["title"] == title)
    response = c.post(
        f"/api/audits/{r['id']}/fix/{f['id']}",
        json=dict(consent=True, settingsVersion=data["settingsVersion"], **kwargs),
    )
    if response.status_code != 200:
        return response
    key = response.json()["id"]
    c.get(f"/api/audits/{key}/events")
    return state(c)["runs"][0]


def stub(monkeypatch, broken=False, disagree=False):
    calls = []

    def invoke(self, role, ctx, settings, stop):
        calls.append((settings.provider, ctx))
        if ctx["phase"] == "repair":
            return dict(
                changes=[
                    dict(
                        id=ctx["finding"]["id"],
                        original="def add_item(name, items=[]):",
                        replacement="def add_item(name, items=None):\n    if items is None:\n        items = []"
                        + (")" if broken else ""),
                        rationale="Use a fresh list.",
                    )
                ]
            ), {}
        findings = []
        if disagree and settings.provider == "ollama":
            findings = [
                dict(
                    title="Unexpected output",
                    path="basket.py",
                    line=3,
                    evidence="Output changed",
                    severity="Low",
                    impact="Caller affected",
                    fix="Preserve output",
                    explanation="The edit changes the output.",
                )
            ]
        return dict(resolved=True, summary="Reviewed", findings=findings), {}

    monkeypatch.setattr(Codex, "invoke", invoke)
    return calls


def approve(c, r):
    return c.post(
        f"/api/audits/{r['id']}/patch/{r['fix']['issue']}", json={"state": "Approved"}
    )


def test_fix_copy_zip_restore_and_patch(client, monkeypatch, tmp_path):
    calls = stub(monkeypatch)
    r = launch(client, notes="Preserve empty lists.")
    assert r["state"] == "Completed" and r["patches"][0]["state"] == "Pending"
    assert (
        len(calls) == 2
        and calls[1][1]["engineer_constraints"] == "Preserve empty lists."
    )
    assert calls[0][1]["finding"]["explanation"] and calls[1][1]["diff"]
    url = "/api/projects/sample/"

    def source():
        return client.get(url + "source?file=basket.py").json()["text"]

    original = source()
    assert "items=[]" in original
    assert approve(client, r).is_success and "items=None" in source()

    def proof(key):
        with zipfile.ZipFile(
            io.BytesIO(client.get(f"/api/audits/{key}/evidence").content)
        ) as z:
            return json.loads(z.read("evidence.json"))

    candidate = proof(r["id"])
    decision = candidate["decisions"][0]
    assert decision["beforeHash"] == digest(original)
    assert decision["afterHash"] == digest(source())
    parent = proof(candidate["parentAudit"])
    item = next(x for x in parent["findings"] if x["id"] == decision["id"])
    assert item["decision"] == "Fixed" and item["history"][-1]["via"] == r["id"]
    assert not approve(client, r).is_success
    assert client.get(url + "export").status_code == 409
    with zipfile.ZipFile(
        io.BytesIO(client.get(url + "export?head=" + r["id"]).content)
    ) as z:
        assert "settings.py" not in z.namelist()
        assert z.read("basket.py").decode().replace("\r\n", "\n") == source()
    patch = client.get(url + "delivery").json()["patch"]
    (tmp_path / "basket.py").write_bytes(original.encode())
    subprocess.run(
        ["git", "apply", "--check", "-"], input=patch.encode(), cwd=tmp_path, check=True
    )
    assert client.post(url + "restore", json={"head": "wrong"}).status_code == 409
    assert client.post(url + "restore", json={"head": r["id"]}).is_success
    assert source() == original


def test_ack_and_regression(client, monkeypatch):
    assert launch(client, "Duplicate dictionary key").status_code == 409
    assert launch(client, "Unpinned requirement", acknowledged=True).status_code == 409
    assert (
        launch(
            client, "Sensitive-looking assignment redacted", acknowledged=True
        ).status_code
        == 409
    )
    stub(monkeypatch, broken=True)
    r = launch(client)
    assert r["patches"][0]["state"] == "Rejected"
    f = r["findings"][0]
    assert (
        f["title"] == "Python syntax error"
        and f["afterFix"]["issue"] == r["fix"]["issue"]
    )
    assert f["afterFix"]["audit"] == r["fix"]["audit"]
    assert (
        "Detected after Fix it now for Mutable default argument"
        in client.get(f"/api/audits/{r['id']}/report").text
    )
    assert not approve(client, r).is_success


def test_cross_provider_review(client, monkeypatch):
    calls = stub(monkeypatch, disagree=True)
    db = client.app.state.db
    db.put("config", "active", dict(secondary=dict(provider="ollama", model="other")))
    r = launch(client)
    assert [c[0] for c in calls] == ["chatgpt", "chatgpt", "ollama"]
    assert (
        r["findings"][0]["origin"] == "Second opinion" and len(r["fix"]["reviews"]) == 2
    )
    assert not approve(client, r).is_success


def test_two_conflicting_approvals(client, monkeypatch):
    calls = stub(monkeypatch)
    a = launch(client)
    assert launch(client).status_code == 409
    assert len(calls) == 2
    # Older databases may already have two pending proposals for the same base.
    db = client.app.state.db
    b = dict(db.get("run", a["id"]), id="eeeeeeeeeeee")
    db.put("run", b["id"], b)
    assert approve(client, a).is_success
    assert db.get("run", b["id"])["patches"][0]["state"] == "Superseded"
    assert approve(client, b).status_code == 409


def test_audit_retires_only_outdated_proposals(client, monkeypatch):
    stub(monkeypatch)
    a = launch(client)
    db = client.app.state.db
    stale = dict(
        db.get("run", a["id"]), id="abc123456789", hashes={"old.py": digest("old")}
    )
    db.put("run", stale["id"], stale)
    job = client.post("/api/audits", json=dict(project="sample", mode="Quick")).json()[
        "id"
    ]
    client.get(f"/api/audits/{job}/events")
    assert db.get("run", stale["id"])["patches"][0]["state"] == "Superseded"
    assert db.get("run", a["id"])["patches"][0]["state"] == "Pending"
    runs = client.get("/api/state?compact=true").json()["runs"]
    scopes = {r["id"]: r["scopeDigest"] for r in runs}
    assert scopes[a["id"]] == scopes[job] != scopes[stale["id"]]


def test_github_new_ref_only(client, monkeypatch):
    db = client.app.state.db
    sha = "a" * 40
    project = dict(
        id="gh",
        github=True,
        revision=sha,
        archive="base",
        name="org/repo",
        path="https://github.com/org/repo",
        head="b" * 12,
    )
    db.put("project", "gh", project)
    db.put("archive", "base", [{"app.py": "x=1\n"}, {"app.py": digest("x=1\n")}, {}])
    db.put("copy", project["head"], {"app.py": {"base": "x=1\n", "text": "x=2\n"}})
    calls = []

    def gh(repo, route, data=None):
        calls.append((repo, route, data))
        if route.startswith("commits/"):
            return {"tree": {"sha": "base"}}
        if route.startswith("trees/"):
            return {
                "tree": [
                    {
                        "path": "app.py",
                        "mode": "100755",
                        "sha": hashlib.sha1(b"blob 5\0x=1\r\n").hexdigest(),
                    }
                ]
            }
        return {"sha": "new"}

    monkeypatch.setattr(delivery, "gh", gh)
    url = "/api/projects/gh/publish"
    assert client.post(url, json={}).status_code == 409 and not calls
    # Legacy snapshots must be reimported before use.
    confirmation = dict(repo=project["name"], revision=sha, head=project["head"])
    assert client.post(url, json=confirmation).status_code == 409 and not calls
    db.put(
        "archive",
        "base",
        [
            {"app.py": "x=1\n"},
            {"app.py": digest("x=1\n")},
            {"policy": "GitHub snapshot"},
        ],
    )
    res = client.post(
        url, json=dict(repo=project["name"], revision=sha, head=project["head"])
    )
    assert (
        res.is_success
        and calls[-1][2]["ref"] == "refs/heads/cybershell/" + project["head"]
    )
    assert calls[-2][2]["parents"] == [sha]
    assert calls[-3][2] == dict(
        base_tree="base",
        tree=[dict(path="app.py", mode="100755", type="blob", content="x=2\r\n")],
    )


@pytest.mark.parametrize(
    ("secondary", "interrupt_at"), [(False, 1), (True, 1), (True, 2), (True, 3)]
)
def test_resume_preserves_required_fix_reviews(
    client, monkeypatch, secondary, interrupt_at
):
    db = client.app.state.db
    if secondary:
        db.put(
            "config", "active", dict(secondary=dict(provider="ollama", model="other"))
        )
    calls = stub(monkeypatch)
    original = Codex.invoke
    count = 0

    def pause_once(self, *args):
        nonlocal count
        count += 1
        if count == interrupt_at:
            raise Blocked("Interrupted")
        return original(self, *args)

    monkeypatch.setattr(Codex, "invoke", pause_once)
    paused = launch(client)
    assert paused["state"] == "Paused"
    assert paused["resumeExtra"] == 1
    base = "/api/audits/" + paused["id"]
    assert client.post(base + "/resume", json={"extra": 0}).status_code == 409
    assert client.post(base + "/resume", json={"extra": 1}).status_code == 200
    client.get(base + "/events")
    result = state(client)["runs"][0]
    assert result["state"] == "Completed", result["error"]
    assert len(result["fix"]["reviews"]) == 1 + int(secondary)
    assert result["patches"][0]["state"] == "Pending"
    assert len(calls) == 2 + int(secondary)


def test_resume_legacy_skipped_fix_review(client, monkeypatch):
    stub(monkeypatch)
    job = launch(client)
    db = client.app.state.db
    run = db.get("run", job["id"])
    run.update(
        state="Paused", error="Increase the budget to finish reviewing the change."
    )
    run["results"].pop("Self-review")
    next(t for t in run["tasks"] if t["name"] == "Self-review")["state"] = "Skipped"
    db.put("run", run["id"], run)
    assert state(client)["runs"][0]["resumeExtra"] == 1
    base = "/api/audits/" + job["id"]
    assert client.post(base + "/resume", json={"extra": 1}).status_code == 200
    client.get(base + "/events")
    assert state(client)["runs"][0]["state"] == "Completed"


def test_retry_includes_regression_evidence(client, monkeypatch):
    stub(monkeypatch, broken=True)
    rejected = launch(client)
    calls = stub(monkeypatch)
    clean = launch(client)
    assert clean["patches"][0]["state"] == "Pending"
    previous = calls[0][1]["previousRejectedAttempt"]
    assert previous["id"] == rejected["id"]
    assert previous["regressions"][0]["title"] == "Python syntax error"


def test_new_test_failure_prevents_approval(client, monkeypatch):
    stub(monkeypatch)
    outcomes = iter(["Passed", "Failed"])
    monkeypatch.setattr(
        "cybershell.engine.run_tests",
        lambda *args: dict(state=next(outcomes), summary="test_cart"),
    )
    result = launch(client, tests=True)
    assert result["findings"][0]["title"] == "Regression test failed"
    assert not approve(client, result).is_success


@pytest.fixture
def local_copy(tmp_path, client, monkeypatch):
    stub(monkeypatch)
    root = tmp_path / "Local shop"
    root.mkdir()
    for name in ("a.py", "b.py"):
        (root / name).write_bytes(
            b"def add_item(name, items=[]):\r\n    return items\r\n"
        )
    (root / "info.md").write_bytes(b"unchanged\n")
    key = client.post(
        "/api/projects", json=dict(path=str(root), authorized=True)
    ).json()["id"]
    base = f"/api/projects/{key}/"
    audits = []
    for _ in range(2):
        audit = client.post("/api/audits", json=dict(project=key, mode="Quick")).json()[
            "id"
        ]
        client.get(f"/api/audits/{audit}/events")
        audits.append(audit)
        run = launch(client)
        assert approve(client, run).is_success
    preview = client.get(base + "local")
    assert preview.is_success, preview.text
    data = preview.json()
    assert data["paths"] == ["a.py", "b.py"]
    assert data["patch"].count("+def add_item(name, items=None):") == 2
    return (
        root,
        base,
        dict(head=data["head"], review=data["review"], confirm=True),
        audits,
    )


def test_local_apply_and_rollback(client, local_copy, tmp_path, server_lifetime):
    root, base, req, audits = local_copy
    original = {p.name: p.read_bytes() for p in root.iterdir()}
    assert b"items=[]" in original["a.py"]
    assert (
        client.post(base + "local/apply", json=dict(req, confirm=False)).status_code
        == 422
    )
    assert (
        client.post(
            base + "local/apply", json=dict(req, path="../other.py")
        ).status_code
        == 422
    )
    assert (
        client.post(base + "local/apply", json=dict(req, review="0" * 64)).status_code
        == 409
    )
    assert original == {p.name: p.read_bytes() for p in root.iterdir()}
    result = client.post(base + "local/apply", json=req)
    assert result.is_success, result.text
    assert result.json()["count"] == 2
    backup = result.json()["backup"]
    assert client.post(base + "local/apply", json=req).status_code == 409
    db = client.app.state.db
    assert (
        db.get("local_backup", backup)["files"]["a.py"]["before"].encode()
        == original["a.py"]
    )
    assert "items=None" in client.get(base + "source").json()["text"]
    assert not client.get(base + "source?audit=" + req["head"]).json()["changed"]
    for name in ("a.py", "b.py"):
        assert b"items=None):\r\n" in (root / name).read_bytes()
    assert original["info.md"] == (root / "info.md").read_bytes()
    assert not any(p.name.startswith(".cybershell-") for p in root.iterdir())
    project_id = base.split("/")[3]
    job = client.post(
        "/api/audits", json=dict(project=project_id, mode="Quick")
    ).json()["id"]
    client.get(f"/api/audits/{job}/events")
    applied_version = db.get("run", job)["localVersion"]
    assert applied_version == db.get("project", project_id)["localVersion"]
    assert db.get("run", job)["state"] == "Completed"
    # Shut down the original server before loading the backup from SQLite.
    server_lifetime.close()
    with TestClient(
        application(tmp_path / "db"),
        base_url="http://127.0.0.1:8717",
        headers={"X-CyberShell": "local"},
    ) as reopened:
        db = reopened.app.state.db
        undo = dict(backup=backup, confirm=True)
        assert reopened.post(base + "local/rollback", json=undo).is_success
        assert reopened.post(base + "local/rollback", json=undo).status_code == 409
        assert db.get("project", project_id)["localVersion"] != applied_version
        compact = reopened.get("/api/state?compact=true").json()
        assert (
            next(r for r in compact["runs"] if r["id"] == job)["localVersion"]
            == applied_version
        )
        assert original == {p.name: p.read_bytes() for p in root.iterdir()}
        assert "items=[]" in reopened.get(base + "source").json()["text"]
        for key in audits:
            assert not any(f.get("fixedBy") for f in db.get("run", key)["findings"])


@pytest.mark.parametrize("name", ["a.py", "info.md"])
def test_local_conflicts_before_apply(client, local_copy, name):
    root, base, req, _ = local_copy
    # Even a CRLF-only change must invalidate the earlier preview.
    file = root / name
    file.write_bytes(
        file.read_bytes().replace(b"\r\n", b"\n") if name == "a.py" else b"edited\n"
    )
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    assert client.post(base + "local/apply", json=req).status_code == 409
    assert before == {p.name: p.read_bytes() for p in root.iterdir()}


def test_rollback_preserves_later_edits(client, local_copy):
    root, base, req, _ = local_copy
    applied = client.post(base + "local/apply", json=req).json()
    (root / "b.py").write_bytes(b"edited by user\n")
    undo = dict(backup=applied["backup"], confirm=True)
    assert client.post(base + "local/rollback", json=undo).status_code == 409
    assert (root / "b.py").read_bytes() == b"edited by user\n"
    assert b"items=None" in (root / "a.py").read_bytes()
    assert client.get(base + "source?audit=" + req["head"] + "&file=b.py").json()[
        "changed"
    ]


def test_partial_failure_and_recovery(client, local_copy, monkeypatch):
    from cybershell import local_changes

    root, base, req, _ = local_copy
    original = {p.name: p.read_bytes() for p in root.iterdir()}
    install = local_changes.install
    calls = 0

    def fail(temp, path):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("Temporary failure")
        install(temp, path)

    monkeypatch.setattr(local_changes, "install", fail)
    assert client.post(base + "local/apply", json=req).status_code == 409
    assert original == {p.name: p.read_bytes() for p in root.iterdir()}
    assert client.get(base + "local").is_success

    def interrupt(temp, path):
        if path.name == "b.py" or b"items=[]" in temp.read_bytes():
            raise OSError("Destination busy")
        install(temp, path)

    monkeypatch.setattr(local_changes, "install", interrupt)
    assert client.post(base + "local/apply", json=req).status_code == 409
    assert client.get(base + "local").status_code == 409
    assert client.post(base + "restore", json={"head": req["head"]}).status_code == 409
    monkeypatch.setattr(local_changes, "install", install)
    assert client.post(
        base + "local/rollback", json=dict(backup=req["head"], confirm=True)
    ).is_success
    assert original == {p.name: p.read_bytes() for p in root.iterdir()}
    assert client.get(base + "local").is_success


def test_local_targets_are_scoped(client, local_copy, monkeypatch):
    import os
    from pathlib import Path

    root, base, req, _ = local_copy
    db = client.app.state.db
    db.put(
        "project",
        "remote",
        dict(id="remote", github=True, path="https://github.com/example/sample"),
    )
    for key in ("sample", "remote"):
        assert (
            client.post(f"/api/projects/{key}/local/apply", json=req).status_code == 409
        )
    # The Windows sandbox disallows creating hardlinks. Simulate the stat
    # result while keeping the inventory and remaining file operations real.
    original = Path.stat

    def multiple_links(path, *args, **kwargs):
        st = original(path, *args, **kwargs)
        if path == root / "b.py":
            values = list(st)
            values[3] = 2
            return os.stat_result(values)
        return st

    monkeypatch.setattr(Path, "stat", multiple_links)
    assert client.post(base + "local/apply", json=req).status_code == 409
    assert b"items=[]" in (root / "b.py").read_bytes()
    assert b"items=[]" in (root / "a.py").read_bytes()


def test_pending_patch_cannot_override_a_dismissal(client, monkeypatch):
    stub(monkeypatch)
    proposal = launch(client)
    parent = proposal["fix"]["audit"]
    url = f"/api/audits/{parent}/findings/{proposal['fix']['issue']}/"
    assert client.post(
        url + "decision", json=dict(action="Dismiss", reason="Wait", days=7, version=0)
    ).is_success
    assert approve(client, proposal).status_code == 409
    assert client.post(
        url + "decision", json=dict(action="Reopen", reason="Ready", version=1)
    ).is_success
    assert approve(client, proposal).is_success
    assert client.get(url + "history").json()["history"][-1]["action"] == "Fix approved"
    item = next(
        f
        for r in state(client)["runs"]
        if r["id"] == parent
        for f in r["findings"]
        if f["id"] == proposal["fix"]["issue"]
    )
    assert item["triage"]["state"] == "Fixed"
    assert client.post(
        "/api/projects/sample/restore", json=dict(head=proposal["id"])
    ).is_success
    assert client.get(url + "history").json()["history"][-1]["action"] == "Restored"
