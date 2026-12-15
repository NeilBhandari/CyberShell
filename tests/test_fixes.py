import hashlib
import io
import subprocess
import zipfile

import pytest
from fastapi.testclient import TestClient

from cybershell import delivery
from cybershell.api import application
from cybershell.runtime import Codex
from cybershell.snapshot import digest


@pytest.fixture
def client(tmp_path):
    with TestClient(
        application(tmp_path / "db"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as c:
        yield c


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
    stub(monkeypatch)
    a = launch(client)
    b = launch(client)
    assert approve(client, b).is_success
    assert approve(client, a).status_code == 409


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
