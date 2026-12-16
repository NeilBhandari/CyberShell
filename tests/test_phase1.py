"""Regression checks for the release audit. No model or host project execution."""

import json

import pytest

from cybershell import engine, fixes, tools
from cybershell.models import SAMPLE, Audit
from cybershell.store import Store


@pytest.fixture
def db():
    store = Store(":memory:")
    store.put(
        "project",
        "sample",
        dict(id="sample", name="orbit-api", path=str(SAMPLE), sample=True),
    )
    yield store
    store.db.close()


class Reviewer:
    def __init__(self):
        self.seen = {}
        self.original = "if cents > 10000:"
        self.after = "if cents >= 10000:"

    def invoke(self, role, context, config, stop):
        self.seen[role] = context
        if role == "Orchestrator":
            return dict(strategy="Boundary review", agents=["QA"]), {}
        if role == "QA":
            return dict(
                findings=[
                    dict(
                        title="Boundary",
                        explanation="The exact discount threshold is skipped.",
                        path="basket.py",
                        line=10,
                        severity="Medium",
                        evidence="strict comparison",
                        impact="Discount missed.",
                        fix="Include equality.",
                    )
                ],
                pytest_code="from basket import discount\ndef test_boundary():\n    assert discount(10000)==9000",
            ), {}
        if role == "Verification":
            return dict(
                decisions=[
                    dict(id=i["id"], decision="supported", reason="reviewed")
                    for i in context["findings"]
                ]
            ), {}
        if context["phase"] == "repair":
            return dict(
                changes=[
                    dict(
                        id=context["finding"]["id"],
                        original=self.original,
                        replacement=self.after,
                        rationale="fix",
                    )
                ]
            ), {}
        return dict(findings=[], summary="ok", resolved=True), {}


def audit(db, model=None, **kwargs):
    opts = dict(project="sample", consent=True, mode="Standard" if model else "Quick")
    return engine.Engine(
        db, engine.create(db, Audit(**{**opts, **kwargs})), runtime=model
    ).execute()


def repair(db, parent, model, title, **kwargs):
    target = next(i for i in parent["findings"] if i["title"] == title)
    req = fixes.FixRequest(
        consent=True, settingsVersion="test", acknowledged=True, **kwargs
    )
    return fixes.FixEngine(
        db, fixes.start_fix(db, parent, target["id"], req), runtime=model
    ).execute()


def evidence(items):
    failed = "failed" in items.values()
    return tools.parse_tests(
        b"pytest\nCYBERSHELL_CASES\n" + json.dumps(items).encode(), int(failed)
    )


@pytest.mark.parametrize("correct,expected", [(False, "Rejected"), (True, "Pending")])
def test_preserve_reproducer(db, monkeypatch, correct, expected):
    inputs = []

    def isolated(files, generated, stop):
        inputs.append(generated)
        passed = "if cents >= 10000:" in files["basket.py"]
        return evidence(
            {"test_boundary": "passed" if passed else "failed", "test_total": "passed"}
        )

    monkeypatch.setattr(engine, "run_tests", isolated)
    model = Reviewer()
    parent = audit(db, model, tests=True, generatedTests=True)
    assert model.seen["Verification"]["tests"][0]["state"] == "Failed"
    with pytest.raises(ValueError, match="Repeat"):
        repair(db, parent, model, "Boundary")
    if not correct:
        model.after = "if cents > 10001:"
    result = repair(db, parent, model, "Boundary", tests=True)
    assert result["state"] == "Completed", result["error"]
    assert result["patches"][0]["state"] == expected
    assert inputs == [parent["generated"]] * 3 and "test_boundary" in inputs[0]


def test_inconsistent_suite():
    compare = tools.compare_tests
    base = evidence({"a": "failed", "b": "passed"})
    assert compare(base, evidence({"a": "passed", "b": "failed"})) == "Failed"
    for result in [
        {"b": "passed"},
        {"a": "passed", "b": "skipped"},
        {"a": "passed", "c": "passed"},
    ]:
        assert compare(base, evidence(result)) == "Inconclusive"
    assert tools.parse_tests(b"1 passed", 0)["state"] == "Inconclusive"
    assert (
        tools.parse_tests(b'x\nCYBERSHELL_CASES\n{"a":"passed"}', 0, True)["state"]
        == "Inconclusive"
    )


def test_insufficient_budget_and_missing_runner(db, monkeypatch):
    result = audit(db, Reviewer(), calls=1)
    assert result["state"] == "Partial"
    assert "QA" in str(result["limitations"])
    monkeypatch.setattr(
        engine,
        "run_tests",
        lambda *a: dict(state="Unavailable", summary="Docker not ready"),
    )
    assert audit(db, tests=True)["state"] == "Inconclusive"


@pytest.mark.parametrize(
    "replacement",
    [
        "pytest==8.0.0  # 9.2.0",
        "other==9.2.0",
        "pytest>9.2.0",
        "pytest==9.2.0\nextra==1",
        "pytest==9.2.0; python_version>'3.11'",
        "pytest[extra]==9.2.0",
    ],
)
def test_bad_pin(db, replacement):
    model = Reviewer()
    model.original = "pytest>=8"
    model.after = replacement
    job = repair(db, audit(db), model, "Unpinned requirement", notes="9.2.0")
    assert job["state"] == "Completed" and not job["patches"]
    assert not db.get("copy", job["id"])


def test_good_pin(db):
    model = Reviewer()
    model.original = "pytest>=8"
    model.after = "pytest==9.2.0"
    result = repair(db, audit(db), model, "Unpinned requirement", notes="9.2.0")
    assert result["patches"][0]["state"] == "Pending"


def test_stale_advisory(db, tmp_path):
    path = tmp_path / "requirements.txt"
    path.write_text("demo==1")
    adv = tools.trivy(
        {
            "Results": [
                dict(
                    Target=path.name,
                    Vulnerabilities=[
                        dict(PkgName="demo", VulnerabilityID="TEST", Severity="Low")
                    ],
                )
            ]
        },
        {path.name: "demo==1"},
    )
    db.put(
        "project",
        "sample",
        dict(id="sample", path=str(tmp_path), name="tmp", advisories=adv),
    )
    assert len(audit(db)["findings"]) == 1
    path.write_text("another==2")
    stale = audit(db)
    assert not stale["findings"] and stale["state"] == "Partial"


@pytest.mark.parametrize("provider", ["anthropic", "openrouter", "xai"])
def test_identity(db, provider, monkeypatch):
    from cybershell import cloud
    from cybershell.models import Plan

    msg = json.dumps(dict(strategy="ok", agents=[]))
    data = dict(
        model="other",
        choices=[dict(message=dict(content=msg))],
        content=[dict(type="text", text=msg)],
    )
    monkeypatch.setattr(cloud, "request", lambda *a, **k: data)

    def send():
        return cloud.invoke(
            provider, "requested", "", Plan, 10, lambda: False, key="synthetic"
        )[1]

    with pytest.raises(cloud.ConnectionFailure, match="different model"):
        send()
    data["model"] = "requested"
    assert send()["reportedModel"] == "requested"
    del data["model"]
    assert "reportedModel" not in send()


@pytest.mark.parametrize("git", [True, False])
def test_scope_policy(db, tmp_path, git):
    import io
    import subprocess
    import zipfile

    from cybershell.delivery import export_zip
    from cybershell.snapshot import scope_id, snapshot

    root = tmp_path
    (root / "src").mkdir()
    for p in (
        "src/main.py",
        "src/internal.py",
        "src/scratch.py",
        "src/allow.py",
        "draft.py",
        "ignored.py",
    ):
        (root / p).write_text("value = 1")
    if git:
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "add", "src", "ignored.py"], cwd=root, check=True)
    (root / ".gitignore").write_text("ignored.py\nsrc/*.py\n!src/main.py\n")
    (root / "src/.gitignore").write_text("!allow.py\n!internal.py\n")
    (root / ".cybershellignore").write_text("**/internal.py\n")
    project = dict(id="sample", path=str(root), name="sample")
    db.put("project", "sample", project)
    expected = {"src/main.py", "src/allow.py"}
    if not git:
        expected.add("draft.py")
    files, hashes, _ = snapshot(root)
    assert set(files) == expected
    assert set(snapshot(root, include_untracked=True)[0]) == expected | {"draft.py"}
    if git:
        assert set(snapshot(root / "src")[0]) == {"main.py", "allow.py"}
    result, _ = export_zip(db, project)
    assert {
        n for n in zipfile.ZipFile(io.BytesIO(result)).namelist() if n.endswith(".py")
    } == expected
    model = Reviewer()
    audit(db, model, sourceScope=scope_id(hashes))
    assert set(model.seen["QA"]["files"]) == expected
    (root / "src/main.py").write_text("changed=True")
    model = Reviewer()
    assert audit(db, model, sourceScope=scope_id(hashes))["state"] == "Paused"
    assert not model.seen


def test_archive_exclusions(monkeypatch, db):
    import io
    import zipfile

    from cybershell import delivery, github

    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.comment = b"a" * 40
        for name, body in {
            ".gitignore": "ignored.py",
            ".cybershellignore": "a/",
            "ignored.py": "1",
            "a/draft.py": "1",
            "main.py": "1",
        }.items():
            z.writestr("demo/" + name, body)
    monkeypatch.setattr(github, "download", lambda *a: io.BytesIO(data.getvalue()))
    name, sha, snapshot = github.fetch("https://github.com/org/demo")
    assert set(snapshot[0]) == {"main.py"}
    result, _ = delivery.export_zip(db, dict(name=name, github=True, revision=sha))
    assert [
        n for n in zipfile.ZipFile(io.BytesIO(result)).namelist() if n.endswith(".py")
    ] == ["main.py"]


def test_incremental_ledger(db, tmp_path):
    original = audit(db)
    repeat = audit(db, incremental=True)
    assert repeat["architecture"]["inScope"] == 0
    assert {f["id"] for f in original["findings"]} == {
        f["id"] for f in repeat["findings"]
    }
    assert repeat["delta"]["carried"] == 4 and repeat["delta"]["added"] == 0
    assert len(audit(db, incremental=True)["findings"]) == 4
    with pytest.raises(ValueError, match="full audit"):
        repair(db, repeat, Reviewer(), "Mutable default argument")
    db.put("project", "sample", dict(id="sample", path=str(tmp_path), name="tmp"))
    for name in ("a.py", "b.py", "c.py"):
        (tmp_path / name).write_text("def test(a=[]): pass")
    audit(db)
    (tmp_path / "a.py").write_text("def test(a=None): pass")
    (tmp_path / "b.py").unlink()
    change = audit(db, incremental=True)
    assert change["delta"] == dict(
        added=0, resolved=1, outOfScope=1, persistent=0, carried=1, unconfirmed=0
    )
    assert change["findings"][0]["path"] == "c.py"


def test_rejection_is_not_resolution(db):
    class Reject(Reviewer):
        def invoke(self, role, context, config, stop):
            if role == "Verification":
                return dict(
                    decisions=[
                        dict(id=f["id"], decision="reject", reason="no")
                        for f in context["findings"]
                    ]
                ), {}
            return super().invoke(role, context, config, stop)

    audit(db)
    result = audit(db, Reject())
    assert result["delta"]["resolved"] == 0 and result["delta"]["unconfirmed"] == 4


def test_line_centered_windows_and_coverage(db, tmp_path):
    from cybershell.api import report
    from cybershell.snapshot import context_windows

    files = {f"doc{i}.md": "tiny" for i in range(30)}
    files["src/api.py"] = "def api(): pass\n" * 600 + "def example(a=[]): pass\n"
    files["src/engine.py"] = "def process(): pass\n" * 500
    snippets, windows = context_windows(files, "QA", [])
    assert {"src/api.py", "src/engine.py"} <= snippets.keys()
    assert sum(map(len, snippets.values())) <= 18000 and len(snippets) <= 15
    assert windows["src/api.py"]["lastLine"] < 601
    db.put("project", "sample", dict(id="sample", path=str(tmp_path), name="tmp"))
    (tmp_path / "app.py").write_text(files["src/api.py"])
    model = Reviewer()
    result = audit(db, model)
    for role in ("QA", "Verification"):
        assert "def example" in model.seen[role]["files"]["app.py"]
        window = model.seen[role]["ranges"]["app.py"]
        assert 1 < window["firstLine"] <= 601 == window["lastLine"]
        task = next(t for t in result["tasks"] if t["name"] == role)
        assert task["ranges"]["app.py"] == window
    assert "of 601" in report(result)
    assert "unverified" in report(result)


def test_masked_syntax(db, tmp_path):
    db.put("project", "sample", dict(id="sample", path=str(tmp_path), name="tmp"))
    (tmp_path / "bad.py").write_text('API_KEY = "masked-example"\ndef broken(\n')
    (tmp_path / "bad.json").write_text('{"token":"masked-example",\n"missing": }')
    model = Reviewer()
    result = audit(db, model)
    assert {"Invalid JSON", "Python syntax error"} <= {
        f["title"] for f in result["findings"]
    }
    assert "masked-example" not in json.dumps([result, model.seen])


def test_unreviewed_and_caps(db, tmp_path):
    db.put("project", "sample", dict(id="sample", path=str(tmp_path), name="tmp"))
    (tmp_path / "app.py").write_text("def bad(default=[]): pass\n" * 25)
    result = audit(db, Reviewer())
    assert result["state"] == "Partial"
    assert len(result["findings"]) == 25
    assert result["findings"][-1]["unreviewed"]
    (tmp_path / "app.py").write_text("def bad(default=[]): pass\n" * 51)
    result = audit(db)
    assert result["state"] == "Partial" and result["truncated"]
    assert len(result["findings"]) == 50


def test_lost_test_code(db, monkeypatch):
    class Long(Reviewer):
        def invoke(self, role, context, config, stop):
            if role == "QA":
                return dict(
                    findings=[],
                    pytest_code="#" + "x" * 6100 + "\ndef test_missing(): assert False",
                ), {}
            return super().invoke(role, context, config, stop)

    monkeypatch.setattr(engine, "run_tests", lambda *a: evidence({"test_a": "passed"}))
    result = audit(db, Long(), tests=True, generatedTests=True)
    assert result["state"] == "Inconclusive" and "test code" in str(
        result["limitations"]
    )


def test_partial_retry_preserves_evidence(db, monkeypatch):
    from cybershell.runtime import Blocked

    class Retry(Reviewer):
        def invoke(self, role, context, config, stop):
            if role == "Orchestrator":
                return dict(strategy="review", agents=["QA", "Performance"]), {}
            if role == "Verification" and not self.seen.get("paused"):
                self.seen["paused"] = True
                raise Blocked("Paused")
            if role == "Remediation":
                return dict(changes=[]), {}
            if role == "Performance":
                return dict(
                    findings=[], pytest_code="def test_perf(): assert False"
                ), {}
            return super().invoke(role, context, config, stop)

    versions = []

    def test(files, code, stop):
        versions.append(code)
        return evidence({"test_initial": "passed"})

    monkeypatch.setattr(engine, "run_tests", test)
    model = Retry()
    run = audit(db, model, mode="Deep", tests=True, generatedTests=True, calls=3)
    assert run["state"] == "Paused"
    run["settings"]["calls"] += 3
    final = engine.Engine(db, run, runtime=model).execute()
    assert final["state"] == "Partial", final["error"]
    assert final["generated"] == versions[-1] and "test_perf" not in final["generated"]


def test_trivy_location_and_markers():
    from cybershell.snapshot import analyze

    path = "requirements.txt"
    rows = "demo>=3; python_version == '3.11' # ==4\n# widget==3\nwidget==2"
    assert [i["line"] for i in analyze(path, rows)] == [1]
    result = tools.trivy(
        dict(
            Results=[
                dict(
                    Target=path,
                    Vulnerabilities=[
                        dict(
                            PkgName="widget",
                            InstalledVersion=v,
                            VulnerabilityID="case",
                            Severity="Low",
                        )
                        for v in ("2", "3")
                    ],
                )
            ]
        ),
        {path: rows},
    )
    assert result[0]["line"] == 3 and not result[0]["unlocated"]
    assert result[1]["unlocated"] and fixes.size(result[1])[0] == "Manual"


def test_wrong_occurrence_does_not_clear_target(db, tmp_path):
    path = tmp_path / "app.py"
    path.write_text("def one(a=[]): pass\ndef two(a=[]): pass")
    db.put("project", "sample", dict(id="sample", path=str(tmp_path), name="tmp"))
    model = Reviewer()
    model.original = path.read_text()
    model.after = "def one(a=[]): pass\ndef two(a=None): pass"
    job = repair(db, audit(db), model, "Mutable default argument")
    assert job["state"] == "Completed" and not job["patches"]


def test_role_cannot_bypass_pin_validation(db):
    original = audit(db)
    issue = next(i for i in original["findings"] if i["role"] == "Dependency")
    issue["role"] = "QA"
    with pytest.raises(ValueError, match="exact reviewed version"):
        repair(db, original, Reviewer(), issue["title"])


def test_incompatible_baseline(db):
    solo = audit(db, Reviewer(), mode="Solo")
    assert len(solo["findings"]) == 1
    quick = audit(db, incremental=True)
    assert len(quick["findings"]) == 4 and quick["architecture"]["inScope"] == 4
    standard = audit(db, Reviewer(), incremental=True)
    assert standard["calls"] == 3 and standard["architecture"]["inScope"] == 4


def test_preview_fingerprints(tmp_path):
    from fastapi.testclient import TestClient

    from cybershell.api import application

    code = tmp_path / "code"
    code.mkdir()
    (code / "app.py").write_text("ok=1")
    (code / ".cybershellignore").write_text("extra.py")
    (code / "extra.py").write_text("draft=1")
    with TestClient(
        application(tmp_path / "db"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as client:
        key = client.post(
            "/api/projects", json=dict(path=str(code), authorized=True)
        ).json()["id"]
        url = f"/api/projects/{key}/"
        assert client.get(url + "scope").json()["paths"] == ["app.py"]
        preview = client.get(url + "export?preview=true").json()
        assert "extra.py" not in preview["paths"]
        download = url + "export?scope=" + preview["scope"]
        assert client.get(download).is_success
        (code / "app.py").write_text("ok=2")
        assert client.get(download).status_code == 409


def test_same_cited_range_for_independent_reviewers(db, tmp_path):
    db.put("project", "sample", dict(id="sample", path=str(tmp_path), name="tmp"))
    db.put("config", "active", dict(secondary=dict(provider="ollama", model="other")))
    (tmp_path / "module.py").write_text(
        "# filler line\n" * 701 + "def compute(items=[]): return items\n"
    )
    calls = []

    class Dual(Reviewer):
        def invoke(self, role, ctx, config, stop):
            if role == "Verification":
                calls.append((config.provider, ctx))
            return super().invoke(role, ctx, config, stop)

    run = audit(db, Dual())
    assert run["state"] == "Completed", run["error"]
    assert [provider for provider, _ in calls] == ["chatgpt", "ollama"]
    assert calls[0][1] == calls[1][1]
    window = calls[0][1]["ranges"]["module.py"]
    assert window["lastLine"] == 702 and window["symbol"] == "compute"
    assert "def compute" in calls[0][1]["files"]["module.py"]
    assert run["findings"][0]["secondReview"].startswith("supported")


def test_new_import_triggers_verification_and_later_carries(db):
    original = audit(db, Reviewer())
    assert original["state"] == "Completed"
    path = "requirements.txt"
    files = {path: (SAMPLE / path).read_text()}
    adv = tools.trivy(
        {
            "Results": [
                dict(
                    Target=path,
                    Vulnerabilities=[
                        dict(
                            PkgName="pytest",
                            InstalledVersion="9",
                            VulnerabilityID="EXAMPLE",
                            Severity="Low",
                        )
                    ],
                )
            ]
        },
        files,
    )
    project = db.get("project", "sample")
    db.put("project", "sample", dict(project, advisories=adv))
    result = audit(db, Reviewer(), incremental=True)
    assert result["calls"] > 0 and result["state"] == "Completed"
    carried = audit(db, Reviewer(), incremental=True)
    assert carried["calls"] == 0
    item = next(i for i in carried["findings"] if i["origin"] == "Trivy import")
    assert item["carriedFrom"] == result["id"] and item["review"] == "reviewed"
