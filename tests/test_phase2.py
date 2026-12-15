"""Workflow tests on private SQLite files and disposable repositories."""

import time

import pytest
from fastapi.testclient import TestClient

from cybershell import issues
from cybershell.api import application


def session(path):
    return TestClient(
        application(path),
        base_url="http://127.0.0.1:8717",
        headers={"X-CyberShell": "local"},
    )


@pytest.fixture
def client(tmp_path):
    with session(tmp_path / "app.sqlite") as c:
        yield c


def project(client, root):
    root.mkdir()
    (root / "example.py").write_text("def new(items=[]): return items\n")
    return client.post(
        "/api/projects", json=dict(path=str(root), authorized=True)
    ).json()["id"]


def audit(client, key, incremental=False):
    run = client.post(
        "/api/audits", json=dict(project=key, mode="Quick", incremental=incremental)
    ).json()["id"]
    client.get(f"/api/audits/{run}/events")
    return latest(client, key)


def latest(client, key):
    return next(
        r for r in client.get("/api/state").json()["runs"] if r["project"] == key
    )


def path(run, index=0):
    return f"/api/audits/{run['id']}/findings/{run['findings'][index]['id']}/"


def test_persistent_decision_follows_line_shifts_and_reopens(tmp_path):
    root = tmp_path / "repo"
    with session(tmp_path / "state.sqlite") as c:
        key = project(c, root)
        first = audit(c, key)
        url = path(first)
        data = dict(action="Dismiss", reason="Covered by the caller", version=0, days=7)
        assert c.post(url + "decision", json=data).is_success
        assert c.post(url + "decision", json=data).status_code == 409
        assert (
            c.post(
                url.replace("/findings/", "/fix/").rstrip("/"),
                json=dict(
                    consent=True,
                    settingsVersion=c.get("/api/state").json()["settingsVersion"],
                ),
            ).status_code
            == 409
        )
        reply = c.get(f"/api/audits/{first['id']}/report").text
        assert "Covered by the caller" in reply and "Dismissed" in reply
    with session(tmp_path / "state.sqlite") as c:
        (root / "example.py").write_text(
            "# moved down a line\ndef new(items=[]): return items\n"
        )
        second = audit(c, key, True)
        old, new = first["findings"][0], second["findings"][0]
        assert old["issueKey"] == new["issueKey"] and old["id"] != new["id"]
        assert second["delta"]["persistent"] == 1 and second["delta"]["added"] == 0
        assert new["triage"]["state"] == "Dismissed"
        assert (
            c.post(
                url + "decision",
                json=dict(action="Reopen", version=1, reason="Changed"),
            ).status_code
            == 409
        )
        current = path(second)
        assert c.post(
            current + "decision", json=dict(action="Assign", assignee="Kai", version=1)
        ).is_success
        assert c.post(
            current + "decision",
            json=dict(action="Reopen", version=2, reason="Requirements changed"),
        ).is_success
        history = c.get(url + "history").json()
        assert history["state"] == "Open" and history["assignee"] == "Kai"
        assert [e["action"] for e in history["history"]] == [
            "Dismiss",
            "Assign",
            "Reopen",
        ]
        (root / "example.py").write_text("def another(items=[]): return items\n")
        another = audit(c, key)["findings"][0]
        assert (
            another["issueKey"] != new["issueKey"] and another["triage"]["version"] == 0
        )


def test_expiration_and_reasons(client):
    base = latest(client, "sample")
    url = path(base)
    for reason, days in [
        (" ", 30),
        ("reason", None),
        ("api_key=exampletext", 10),
        ("reason", 366),
    ]:
        data = dict(action="Accept risk", reason=reason, version=0, days=days)
        assert client.post(url + "decision", json=data).status_code in (409, 422)
    assert client.post(
        url + "decision",
        json=dict(action="Accept risk", reason="Temporary", version=0, days=1),
    ).is_success
    doc = client.app.state.db.all("issue")[0]
    assert issues.status(doc, doc["expires"] - 1)["state"] == "Risk accepted"
    assert issues.status(doc, doc["expires"])["state"] == "Open"
    doc["expires"] = time.time() - 1
    client.app.state.db.put("issue", doc["id"], doc)
    result = latest(client, "sample")["findings"][0]
    assert result["triage"]["state"] == "Open" and result["triage"]["expired"]


def test_duplicate_locations_and_projects_are_independent(client, tmp_path):
    keys = [project(client, tmp_path / name) for name in ["a", "b"]]
    for name in ("a", "b"):
        (tmp_path / name / "example.py").write_text("def duplicate(x=[]): pass\n" * 2)
    findings = [f for key in keys for f in audit(client, key)["findings"]]
    assert len(set(f["issueKey"] for f in findings)) == 4


def preview(client, **data):
    r = client.post("/api/storage/preview", json=data)
    assert r.is_success, r.text
    body = r.json()
    return body, {**data, "token": body["token"], "confirm": body["label"]}


def test_cache_and_stale_previews(client):
    db = client.app.state.db
    assert client.get("/api/storage").json()["bytes"] > 0
    p, req = preview(client, action="cache")
    assert p["counts"] == {"cache": 4}
    db.put("cache", "test", [])
    assert client.post("/api/storage/clear", json=req).status_code == 409
    _, req = preview(client, action="cache")
    assert (
        client.post("/api/storage/clear", json={**req, "confirm": ""}).status_code
        == 409
    )
    assert client.post("/api/storage/clear", json=req).is_success
    assert not db.all("cache") and db.get("project", "sample") and db.all("run")


def test_prune_keeps_audits_used_by_current_history(client):
    db = client.app.state.db
    old = db.all("run")[0]
    old["started"] -= 150 * 86400
    db.put("run", old["id"], old)
    carried = audit(client, "sample", True)
    retained, req = preview(client, action="prune", project="sample", days=30)
    assert not retained["counts"] and retained["kept"] == 2
    audit(client, "sample")
    db.put("run", carried["id"], dict(carried, started=time.time() - 60 * 86400))
    p, req = preview(client, action="prune", project="sample", days=30)
    assert p["counts"]["run"] == 2 and p["kept"] == 1
    assert client.post("/api/storage/clear", json=req).is_success
    assert len(db.all("run")) == 1
    assert (
        client.post(
            "/api/storage/preview", json=dict(action="forget", project="sample")
        ).status_code
        == 409
    )


def test_forget_only_local_state_after_warning(client, tmp_path):
    root = tmp_path / "repo"
    key = project(client, root)
    run = audit(client, key)
    db = client.app.state.db
    repo = db.get("project", key)
    db.put("project", key, dict(repo, pendingLocal=run["id"]))
    assert (
        client.post(
            "/api/storage/preview", json=dict(action="forget", project=key)
        ).status_code
        == 409
    )
    db.put("project", key, dict(repo, backup=run["id"]))
    db.put("local_backup", run["id"], {"files": {"example.py": {}}})
    db.put("copy", run["id"], {"example.py": {}})
    db.put("config", "active", dict(calls=5))
    p, req = preview(client, action="forget", project=key)
    assert p["loseChanges"] and p["counts"]["local_backup"] == 1
    assert client.post("/api/storage/clear", json=req).status_code == 409
    assert client.post(
        "/api/storage/clear", json=dict(req, loseChanges=True)
    ).is_success
    assert db.settings().calls == 5 and not db.get("project", key)
    for kind in ("run", "local_backup", "copy"):
        assert not db.get(kind, run["id"])
    assert (root / "example.py").read_text() == "def new(items=[]): return items\n"
    assert db.get("project", "sample")


def test_class_change_and_stale_review(client, tmp_path):
    root = tmp_path / "repo"
    key = project(client, root)
    method = "\n    def add(self, items=[]): return items\n"
    source = root / "example.py"
    source.write_text("class Orders:" + method)
    base = audit(client, key)
    decision = dict(action="Acknowledge", reason="Known", version=0)
    assert client.post(path(base) + "decision", json=decision).is_success
    source.write_text("class Invoices:" + method)
    assert (
        client.post(path(base) + "decision", json=dict(decision, version=1)).status_code
        == 409
    )
    changed = audit(client, key)["findings"][0]
    assert changed["issueKey"] != base["findings"][0]["issueKey"]
    assert changed["triage"]["state"] == "Open"


def test_rejection_after_line_shift_is_not_resolved(client, tmp_path):
    from cybershell.engine import reconcile

    root = tmp_path / "repo"
    key = project(client, root)
    prev = audit(client, key)
    file = root / "example.py"
    file.write_text("# changed\n" + file.read_text())
    new = audit(client, key)
    current = client.app.state.db.get("run", new["id"])
    current["findings"][0]["status"] = "Rejected"
    reconcile(current, prev)
    assert current["delta"]["resolved"] == 0 and current["delta"]["unconfirmed"] == 1


def test_workspace_only_loads_full_evidence_on_demand(client):
    db = client.app.state.db
    original = db.all("run")[0]
    for index in range(37):
        db.put(
            "run",
            str(index),
            dict(
                original,
                id=str(index),
                started=original["started"] + index + 1,
                generated="case body " * 900,
            ),
        )
    compact = client.get("/api/state?compact=true").json()["runs"]
    assert len(compact) == 38 and all(r["brief"] for r in compact)
    assert (
        compact[0]["findings"]
        and not compact[1]["findings"]
        and compact[1]["openCount"] == 4
    )
    assert not any(r["generated"] for r in compact)
    page = client.get("/api/state?compact=true&history=1&focus=2").json()["runs"]
    assert all(r["findings"] for r in page[15:30])
    assert not page[14]["findings"] and not page[30]["findings"]
    assert next(r for r in page if r["id"] == "2")["generated"].startswith("case body")


def test_disposable_new_branch_with_real_git_objects(tmp_path, client, monkeypatch):
    """Exercise publication against local Git objects. No GitHub requests or credentials."""
    import os
    import subprocess

    from cybershell import delivery
    from cybershell.snapshot import digest

    root = tmp_path / "test.git"
    subprocess.run(["git", "init", "--bare", "-q", root], check=True)

    def git(*args, data=None):
        return (
            subprocess.run(
                [
                    "git",
                    "-C",
                    root,
                    "-c",
                    "user.name=CyberShell Tests",
                    "-c",
                    "user.email=qa@example.invalid",
                    *args,
                ],
                input=data,
                capture_output=True,
                env={
                    **os.environ,
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull,
                },
                check=True,
            )
            .stdout.decode()
            .strip()
        )

    def tree(content):
        blob = git("hash-object", "-w", "--stdin", data=content.encode())
        sha = git("mktree", data=f"100644 blob {blob}\tapp.py\n".encode())
        return sha, blob

    source = "value = 1\n"
    original, blob = tree(source)
    sha = git("commit-tree", original, "-m", "Fixture")
    git("update-ref", "refs/heads/main", sha)
    db = client.app.state.db
    repo = dict(
        id="test",
        name="example/project",
        github=True,
        revision=sha,
        archive="test." + sha,
        head="abc123def456",
        path="https://github.com/example/project",
    )
    db.put("project", "test", repo)
    db.put(
        "archive",
        repo["archive"],
        [
            {"app.py": source},
            {"app.py": digest(source)},
            dict(policy="GitHub snapshot"),
        ],
    )
    db.put("copy", repo["head"], {"app.py": {"base": source, "text": "value = 2\n"}})

    def local(repo_name, route, data=None):
        assert repo_name == repo["name"]
        if route == "commits/" + sha:
            return dict(tree=dict(sha=original))
        if route == "trees/" + original + "?recursive=1":
            return dict(tree=[dict(path="app.py", mode="100644", sha=blob)])
        if route == "trees":
            assert data["base_tree"] == original and len(data["tree"]) == 1
            return dict(sha=tree(data["tree"][0]["content"])[0])
        if route == "commits":
            assert data["parents"] == [sha]
            return dict(
                sha=git("commit-tree", data["tree"], "-p", sha, "-m", data["message"])
            )
        assert (
            route == "refs" and data["ref"] == "refs/heads/cybershell/" + repo["head"]
        )
        git("update-ref", data["ref"], data["sha"], "0" * 40)

    monkeypatch.setattr(delivery, "gh", local)
    confirmation = dict(repo=repo["name"], revision=sha, head=repo["head"])
    response = client.post("/api/projects/test/publish", json=confirmation)
    assert response.is_success
    assert git("rev-parse", "main") == sha
    assert git("show", "main:app.py") == "value = 1"
    assert git("show", "cybershell/" + repo["head"] + ":app.py") == "value = 2"
    assert git("rev-parse", "cybershell/" + repo["head"] + "^") == sha
