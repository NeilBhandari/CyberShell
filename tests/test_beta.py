"""Beta coverage for Java prices, CI decisions and opt-in authenticated snapshots."""

import io
import json
import subprocess
import zipfile
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from cybershell import ci, compare, delivery, github, rules
from cybershell.api import application
from cybershell.snapshot import checked, snapshot

SHA = "a" * 40
URL = "https://github.com/org/repo"
IMPORT = "/api/projects/github"


@pytest.fixture
def client(tmp_path):
    with TestClient(
        application(tmp_path / "db"),
        base_url="http://127.0.0.1",
        headers={"X-CyberShell": "local"},
    ) as c:
        yield c


@pytest.mark.parametrize(
    "definition,warning",
    [
        ("double price(int cents){return cents/100;}", True),
        ("double price(int cents){return (double)(cents/100);}", True),
        ("double price(int cents){return cents/1_000;}", True),
        ("double price(int cents){return (double)cents/1_000;}", False),
        ("double price(int cents){return (double)(cents/100.0);}", False),
        ("double price(int cents){return cents/100.0;}", False),
        ("float ratio(int count,long size){return (count / size);}", True),
        ("double ratio(double count,int size){return count/size;}", False),
        ("double ratio(int count,int size){return (double)count/size;}", False),
        ("double price(){int pennies=199; return pennies/100;}", True),
        ("double price(){double cents=200; return cents/100;}", False),
        ("double price(int cents){double result = cents / 100; return result;}", True),
        ("double price(){return 1 / 4;}", True),
        ("double price(){return 4 / 2;}", False),
        ("int price(int cents){return cents/100;}", False),
        ("double price(int cents){return cents/1;}", False),
        ("double price(int cents){return 0/cents;}", False),
        ("double price(int cents){return cents % 100;}", False),
        ("double price(int amount){return -amount/100L;}", True),
        (
            "double price(int amount){if(amount>0){return amount / 100;} return 0;}",
            True,
        ),
        (
            "double price(int amount){java.util.function.Supplier<Integer> s=()->{return amount/100;}; return s.get();}",
            False,
        ),
        ("double price(){return compute()/100;}", False),
        ("double price(int cents){return cents/100f;}", False),
    ],
)
def test_java_prices(definition, warning):
    findings, ok = checked("Price.java", "class Price {" + definition + "}", {})
    assert ok
    assert [f["title"] for f in findings] == (
        [rules.TRUNCATION.title] if warning else []
    )


def repos(tmp_path):
    base = tmp_path / "base"
    head = tmp_path / "head"
    for folder in (base, head):
        folder.mkdir()
        (folder / "keep.js").write_text("const check = x => x === NaN;")
    (base / "Total.java").write_text(
        "class Total { double price(int cents) {return cents/100.0;} }"
    )
    (head / "Total.java").write_text(
        "class Total { double price(int cents) {return cents/100;} }"
    )
    return base, head


@pytest.mark.parametrize(
    "threshold,exit_code", [("low", 1), ("Medium", 1), ("High", 0), ("critical", 0)]
)
@pytest.mark.parametrize("baseline", [True, False])
def test_ci_thresholds(tmp_path, threshold, exit_code, baseline, capsys):
    base, head = repos(tmp_path)
    out = tmp_path / "proof.zip"
    args = [str(head), "--output", str(out), "--fail-on", threshold]
    if baseline:
        args.extend(["--base", str(base)])
    assert ci.main(args) == exit_code
    assert "below threshold" in capsys.readouterr().out
    with zipfile.ZipFile(out) as z:
        report = z.read("report.md").decode()
        result = json.loads(z.read("evidence.json"))
    assert result["blockAt"] == threshold.capitalize()
    assert result["blocking"] == (1 if baseline else 2) * exit_code
    assert result["warnings"] == (1 if baseline else 2) * (1 - exit_code)
    assert ("**Blocked**" if exit_code else "**Passed**") in report
    assert threshold.capitalize() + " or above" in report


def test_review_defaults_override_and_evidence(client, tmp_path, monkeypatch):
    before, after = repos(tmp_path)
    monkeypatch.setattr(compare, "revisions", lambda *a: ("a" * 40, "b" * 40))
    monkeypatch.setattr(
        compare, "metadata", lambda *a: {"merge_base_commit": {"sha": "c" * 40}}
    )
    monkeypatch.setattr(
        github, "at", lambda repo, rev: snapshot(before if rev == "c" * 40 else after)
    )
    req = dict(authorized=True, url=URL + "/pull/4")
    unchanged = client.post("/api/pulls", json=req).json()
    assert unchanged["state"] == "Passed" and unchanged["warnings"] == 1
    state = client.get("/api/state").json()
    saved = client.post(
        "/api/settings",
        json=dict(
            state["settings"], configVersion=state["configVersion"], blockAt="Medium"
        ),
    )
    assert saved.is_success
    regular = client.post("/api/pulls", json=req).json()
    assert regular["state"] == "Blocked" and regular["blocking"] == 1
    assert "Medium" in regular["comment"] and "1 blocking" in regular["comment"]
    assert regular["reviewId"] != unchanged["reviewId"]
    one = client.post("/api/pulls", json=dict(req, blockAt="Critical")).json()
    assert one["state"] == "Passed"
    assert client.get("/api/state").json()["settings"]["blockAt"] == "Medium"
    assert client.post("/api/pulls", json=dict(req, blockAt="None")).status_code == 422


def archive(sha=SHA):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.comment = sha.encode()
        z.writestr("org-repo-123/a.py", b"def add(x=[]): return x\n")
    return buf.getvalue()


def cli(monkeypatch, raw, status=0):
    proc = MagicMock()
    proc.__enter__.return_value = proc
    proc.stdout = io.BytesIO(raw)
    proc.wait.return_value = status
    proc.poll.return_value = status
    cmd = MagicMock(return_value=proc)
    monkeypatch.setattr(github.shutil, "which", lambda name: "gh")
    monkeypatch.setattr(github.subprocess, "Popen", cmd)
    return cmd


def test_private_import_saved_source_audit_and_export(client, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "never-forward-this")
    monkeypatch.setattr(
        github, "download", lambda *a: pytest.fail("unexpected public fallback")
    )
    cmd = cli(monkeypatch, archive())
    req = dict(url=URL + ".git", authorized=True, authenticated=True)
    assert client.post(IMPORT, json=dict(req, authorized=False)).status_code == 422
    assert not cmd.called
    obj = client.post(IMPORT, json=req).json()
    key = obj["id"]
    assert cmd.call_args.args[0] == [
        "gh",
        "api",
        "--hostname",
        "github.com",
        "--method",
        "GET",
        "repos/org/repo/zipball",
    ]
    assert "GH_TOKEN" not in cmd.call_args.kwargs["env"]
    assert cmd.call_args.kwargs["stderr"] == subprocess.DEVNULL
    stored = client.app.state.db.get("project", key)
    assert stored["authenticated"] and stored["revision"] == SHA
    assert "never-forward-this" not in str(stored)
    base = f"/api/projects/{key}/"
    assert "def add" in client.get(base + "source").json()["text"]
    job = client.post("/api/audits", json=dict(project=key, mode="Quick")).json()["id"]
    client.get(f"/api/audits/{job}/events")
    run = client.app.state.db.get("run", job)
    assert run["state"] == "Completed" and run["calls"] == 0 and run["findings"]
    assert cmd.call_count == 1
    cmd = cli(monkeypatch, archive())
    res = client.get(base + "export?authenticated=true&revision=" + SHA)
    assert res.status_code == 200, res.text
    assert cmd.call_args.args[0][-1] == "repos/org/repo/zipball/" + SHA
    with zipfile.ZipFile(io.BytesIO(res.content)) as z:
        assert z.namelist() == ["a.py"]
    cli(monkeypatch, archive("b" * 40))
    assert (
        client.get(base + "export?authenticated=true&revision=" + SHA).status_code
        == 409
    )


def test_switch_same_commit_access_modes(client, monkeypatch):
    monkeypatch.setattr(github, "download", lambda *a: io.BytesIO(archive()))
    req = dict(url=URL, authorized=True)
    cmd = cli(monkeypatch, archive())
    key = client.post(IMPORT, json=req).json()["id"]
    assert not cmd.called
    path = f"/api/projects/{key}/export?revision={SHA}"
    preview = client.get(path + "&preview=true").json()["scope"]
    for use in (True, False):
        assert (
            client.post(IMPORT, json=dict(req, authenticated=use)).json()["id"] == key
        )
        assert client.app.state.db.get("project", key)["authenticated"] is use
        old = path if use else path + "&authenticated=true"
        assert client.get(old + "&preview=true").status_code == 409
        assert client.get(old + "&scope=" + preview).status_code == 409
    assert cmd.call_count == 1


def test_pr_whitespace_does_not_create_a_new_finding(tmp_path):
    path = tmp_path / "Total.java"

    def scan(expression, method="price"):
        path.write_text(
            f"class Total {{ double {method}(int cents) {{ return {expression}; }} }}"
        )
        return compare.quick(snapshot(tmp_path))

    base = scan("cents / 100")
    head = scan("cents/100")
    diff = compare.compare(base, head, "Medium")
    assert diff["state"] == "Passed" and len(diff["groups"]["persistent"]) == 1
    assert compare.compare(base, scan("cents/200"), "Medium")["state"] == "Blocked"
    assert (
        compare.compare(base, scan("cents/100", "tax"), "Medium")["state"] == "Blocked"
    )


@pytest.mark.parametrize("expr,level", [("4 / 0", "High"), ("cents / 100", "Medium")])
def test_masked_file_whitespace_in_ci_and_github(tmp_path, monkeypatch, expr, level):
    def sample(name, expression):
        folder = tmp_path / name
        folder.mkdir()
        code = (
            'class Price {\nString demo_token = "PLACEHOLDER";\ndouble price(int cents){\nreturn '
            + expression
            + ";\n}\n}"
        )
        (folder / "Price.java").write_text(code)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.comment = (name * 40).encode()
            z.writestr(name + "/Price.java", code)
        return folder, buf

    base, a = sample("a", expr)
    head, b = sample("b", expr.replace(" ", ""))
    evidence = tmp_path / "proof.zip"
    assert (
        ci.main(
            [
                str(head),
                "--base",
                str(base),
                "--fail-on",
                level,
                "--output",
                str(evidence),
            ]
        )
        == 0
    )
    with zipfile.ZipFile(evidence) as z:
        report = z.read("evidence.json")
        assert b"PLACEHOLDER" not in report and b"ruleContext" not in report
        assert json.loads(report)["groups"]["new"] == []
    monkeypatch.setattr(github, "download", lambda repo, rev: a if rev == SHA else b)
    before, after = (
        compare.quick(github.at("org/repo", letter * 40)) for letter in "ab"
    )
    assert compare.compare(before, after, level)["state"] == "Passed"
    original = snapshot(base)
    assert "[REDACTED]" in original[0]["Price.java"]
    assert "ruleContext" not in str(original[2]["maskedChecks"])
    assert "maskMatches" not in original[2]
    changed = head / "Price.java"
    changed.write_text(
        changed.read_text().replace("PLACEHOLDER", "UPDATED_PLACEHOLDER")
    )
    new = compare.quick(snapshot(head, comparison=True))
    assert compare.compare(before, new, "Medium")["state"] == "Blocked"


def test_incomplete_results_with_blockers_agree_in_both_modes(tmp_path):
    base, head = repos(tmp_path)
    methods = [f"double p{i}(int c){{return c/100;}}" for i in range(60)]
    (head / "Total.java").write_text("class Total {\n" + "\n".join(methods) + "\n}")
    for index, args in enumerate(([], ["--base", str(base)])):
        for level, expected in (("Medium", 1), ("High", 2)):
            out = tmp_path / f"report{index}{level}.zip"
            assert (
                ci.main([str(head), "--fail-on", level, "--output", str(out), *args])
                == expected
            )
            with zipfile.ZipFile(out) as z:
                result = json.loads(z.read("evidence.json"))
            assert result.get("head", result)["state"] == "Partial"


def test_import_permissions_failure_is_local(client, monkeypatch):
    req = dict(authorized=True, url=URL, authenticated=True)
    cmd = cli(monkeypatch, b"private-error-detail", 1)
    for url in (
        URL + "/tree/dev",
        URL + "?auth=token",
        "https://different.org/owner/app",
    ):
        assert client.post(IMPORT, json=dict(req, url=url)).status_code == 400
    assert not cmd.called
    message = client.post(IMPORT, json=req)
    assert message.status_code == 400 and "gh auth status" in message.text
    assert "private-error-detail" not in message.text
    monkeypatch.setattr(github.shutil, "which", lambda name: None)
    assert "Install GitHub CLI" in client.post(IMPORT, json=req).text
    assert not any(p.get("github") for p in client.get("/api/state").json()["projects"])


def test_cli_profile_matches_for_import_and_publication(monkeypatch, tmp_path):
    monkeypatch.setenv("GH_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("GH_HOST", "ignore.invalid")
    cmd = cli(monkeypatch, archive())
    github.authenticated_download("org/repo")
    publish = MagicMock(return_value=subprocess.CompletedProcess([], 0, b"{}"))
    monkeypatch.setattr(delivery.subprocess, "run", publish)
    delivery.gh("org/repo", "example")
    env = cmd.call_args.kwargs["env"]
    assert env == publish.call_args.kwargs["env"]
    assert env["GH_CONFIG_DIR"] == env["XDG_CONFIG_HOME"] == str(tmp_path)
    assert "GH_HOST" not in env


def test_oversized_authenticated_archive_stops_reader(client, monkeypatch):
    monkeypatch.setattr(github, "LIMIT", 10)
    cmd = cli(monkeypatch, archive())
    proc = cmd.return_value
    proc.poll.return_value = None
    res = client.post(IMPORT, json=dict(authorized=True, url=URL, authenticated=True))
    assert res.status_code == 400
    assert proc.stdout.tell() == 11 and proc.kill.called
