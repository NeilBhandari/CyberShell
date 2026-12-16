"""Offline contract tests for agent permissions, evidence and recovery."""

import json
import threading

import pytest

from cybershell import engine, runtime, tools
from cybershell.engine import Engine, create, merge, patches
from cybershell.models import LUNA, Audit, Settings
from cybershell.snapshot import context_files, snapshot
from cybershell.store import Store


@pytest.fixture()
def workspace(tmp_path):
    (tmp_path / "cart.py").write_text("def price(cents):\n    return cents\n")
    db = Store(":memory:")
    db.put("project", "cart", {"name": "cart", "path": str(tmp_path)})
    yield db
    db.db.close()


def test_chatgpt_only_and_no_implicit_escalation(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "never-forward")
    monkeypatch.setenv("CODEX_API_KEY", "never-forward")
    monkeypatch.setenv("OPENAI_BASE_URL", "never-forward")
    assert "never-forward" not in runtime.clean_env().values()
    config = Settings()
    assert all(config.selection(role) == (LUNA, "low") for role in config.profiles)
    for state in (
        {"authenticated": False, "models": {LUNA: ["low"]}},
        {"authenticated": True, "models": {"some-other-model": ["low"]}},
        {"authenticated": True, "models": {LUNA: ["high"]}},
    ):
        with pytest.raises(runtime.Blocked):
            runtime.validate(state, LUNA, "low")


def test_no_consent_no_model_task(workspace):
    with pytest.raises(ValueError):
        create(workspace, Audit(project="cart", mode="Standard"))
    assert not workspace.all("run")


def test_redaction_and_context_boundaries(tmp_path):
    (tmp_path / "app.py").write_text('API_KEY = "example-placeholder"\n')
    (tmp_path / ".env").write_text("example-placeholder")
    (tmp_path / "credentials.json").write_text("{}")
    (tmp_path / "requirements.txt").write_text("pytest>=8\n")
    (tmp_path / "test_example.py").write_text("# tests\n")
    files, _, _ = snapshot(tmp_path)
    assert set(files) == {"app.py", "requirements.txt", "test_example.py"}
    assert "example-placeholder" not in json.dumps(files)
    assert "[REDACTED]" in files["app.py"]
    assert set(context_files(files, "Dependency", [])) == {"requirements.txt"}
    assert not context_files(files, "Security", [])
    issues = [{"path": "app.py"}, {"path": "test_example.py"}]
    assert not context_files(files, "Remediation", issues)


def test_quick_mode_is_offline_and_cached(workspace, monkeypatch, tmp_path):
    monkeypatch.setattr(
        runtime.Codex, "invoke", lambda *a: pytest.fail("Unexpected runtime call")
    )
    (tmp_path / "test_invalid.py").write_text("def unfinished(\n")
    for _ in range(2):
        run = create(workspace, Audit(project="cart", mode="Quick"))
        report = Engine(workspace, run).execute()
        assert report["state"] == "Completed"
        assert report["calls"] == 0
        assert report["findings"][0]["path"] == "test_invalid.py"
    assert any("cached" in event["message"] for event in report["events"])


def test_cancel_before_dispatch(workspace):
    event = threading.Event()
    event.set()
    run = create(workspace, Audit(project="cart", consent=True))
    result = Engine(workspace, run, cancel=event).execute()
    assert result["state"] == "Cancelled"
    assert result["calls"] == 0


class ControlledRuntime:
    """Deliberately pause once, then return one valid and one invalid location."""

    def __init__(self):
        self.history = []

    def invoke(self, role, context, settings, stop):
        self.history.append(role)
        if role == "Orchestrator":
            return {"strategy": "Check price", "agents": ["QA", "QA"]}, {}
        if role == "QA":
            if self.history.count("QA") == 1:
                raise runtime.Blocked("Usage limit reached")
            issue = dict(
                title="Question about price",
                explanation="Check whether the amount is already in cents.",
                path="cart.py",
                line=2,
                evidence="return cents",
                severity="Low",
                impact="Review needed",
                fix="Review contract",
            )
            return {"findings": [issue, {**issue, "line": 1000}], "pytest_code": ""}, {}
        assert role == "Verification"
        return {
            "decisions": [
                {"id": f["id"], "decision": "supported", "reason": "Only an opinion"}
                for f in context["findings"]
            ]
        }, {}


def test_resume_skips_completed_nodes_and_ai_cannot_self_verify(workspace):
    fake = ControlledRuntime()
    run = create(workspace, Audit(project="cart", consent=True))
    paused = Engine(workspace, run, runtime=fake).execute()
    assert paused["state"] == "Paused"
    saved = workspace.get("run", run["id"])
    final = Engine(workspace, saved, runtime=fake).execute()
    assert final["state"] == "Completed"
    tasks = {t["name"]: t for t in final["tasks"]}
    assert tasks["QA"]["attempts"] == 2
    assert tasks["QA"]["effort"] == "low"
    assert tasks["Orchestrator"]["attempts"] == 1
    assert 0 <= tasks["Orchestrator"]["startedOffset"] <= paused["duration"]
    assert paused["duration"] <= tasks["QA"]["startedOffset"] <= final["duration"]
    assert fake.history == ["Orchestrator", "QA", "QA", "Verification"]
    assert len(final["findings"]) == 1
    assert final["findings"][0]["status"] != "Verified"


def test_resume_after_source_change_stays_paused(workspace, tmp_path):
    fake = ControlledRuntime()
    run = create(workspace, Audit(project="cart", consent=True))
    Engine(workspace, run, runtime=fake).execute()
    (tmp_path / "cart.py").write_text("PRICE = 100\n")
    final = Engine(workspace, workspace.get("run", run["id"]), runtime=fake).execute()
    assert final["state"] == "Paused"
    assert "changed" in final["error"]
    assert fake.history == ["Orchestrator", "QA"]


def test_exhausted_budget_cannot_convert_failure_to_success(workspace):
    fake = ControlledRuntime()
    run = create(workspace, Audit(project="cart", consent=True, calls=2))
    first = Engine(workspace, run, runtime=fake).execute()
    assert first["state"] == "Paused"
    resumed = Engine(workspace, workspace.get("run", run["id"]), runtime=fake).execute()
    assert resumed["state"] == "Paused"
    assert resumed["calls"] == 2
    assert fake.history == ["Orchestrator", "QA"]


def test_incremental_checks_keep_unchanged_test_modules(
    workspace, tmp_path, monkeypatch
):
    (tmp_path / "test_cart.py").write_text("# test fixture\n")
    base = create(workspace, Audit(project="cart", mode="Quick"))
    assert Engine(workspace, base).execute()["state"] == "Completed"
    (tmp_path / "cart.py").write_text("PRICE = 90\n")
    sent = []

    def capture(files, generated, stop):
        sent.append(set(files))
        return {"state": "Unavailable", "summary": "No runtime in unit test"}

    monkeypatch.setattr(engine, "run_tests", capture)
    job = create(
        workspace, Audit(project="cart", mode="Quick", incremental=True, tests=True)
    )
    result = Engine(workspace, job).execute()
    assert result["architecture"]["inScope"] == 1
    assert sent == [{"cart.py", "test_cart.py"}]


def test_process_restart_preserves_completed_nodes(tmp_path):
    path = tmp_path / "temporary.sqlite"
    db = Store(path)
    db.put(
        "run",
        "one",
        {
            "id": "one",
            "state": "Running",
            "tasks": [
                {"state": "Completed"},
                {"state": "Running"},
                {"state": "Waiting"},
            ],
        },
    )
    db.db.close()
    recovered = Store(path)
    try:
        job = recovered.get("run", "one")
        assert job["state"] == "Paused"
        assert [t["state"] for t in job["tasks"]] == ["Completed", "Paused", "Paused"]
    finally:
        recovered.db.close()


def test_incremental_resume_does_not_switch_baseline(workspace, tmp_path):
    initial = create(workspace, Audit(project="cart", mode="Quick"))
    Engine(workspace, initial).execute()
    (tmp_path / "cart.py").write_text("def price(cents):\n    return cents * 2\n")
    job = create(workspace, Audit(project="cart", consent=True, incremental=True))
    fake = ControlledRuntime()
    assert Engine(workspace, job, runtime=fake).execute()["state"] == "Paused"
    newer = create(workspace, Audit(project="cart", mode="Quick"))
    Engine(workspace, newer).execute()
    final = Engine(workspace, workspace.get("run", job["id"]), runtime=fake).execute()
    assert final["state"] == "Completed"
    assert final["baselineId"] == initial["id"]
    assert final["architecture"]["inScope"] == 1
    assert final["findings"]


def test_isolation_has_no_host_fallback(monkeypatch):
    monkeypatch.delenv("CYBERSHELL_DOCKER_WSL", raising=False)
    monkeypatch.setattr(tools.docker_runtime.shutil, "which", lambda _: None)
    monkeypatch.setattr(tools.docker_runtime, "desktop_cli", lambda: None)
    monkeypatch.setattr(
        tools.subprocess, "Popen", lambda *a, **kw: pytest.fail("Host process started")
    )
    assert tools.run_tests({}, "", lambda: False)["state"] == "Unavailable"


def test_distinct_advisories_same_manifest_line():
    report = {
        "Results": [
            {
                "Target": "requirements.txt",
                "Vulnerabilities": [
                    {"VulnerabilityID": key, "PkgName": "widget", "Severity": "High"}
                    for key in ["EXAMPLE-A", "EXAMPLE-B", "EXAMPLE-A"]
                ],
            }
        ]
    }
    findings = []
    for item in tools.trivy(report, {"requirements.txt": "widget==1.0"}):
        merge(findings, item)
    assert len(findings) == 2
    assert all(i["status"] == "Reported" for i in findings)


def test_deep_patch_keeps_unterminated_lines_separate():
    files = {"cart.py": "price = 4"}
    issue = dict(id="a", path="cart.py", line=1, title="Example", status="Verified")
    change = dict(
        id="a", original="price = 4", replacement="price = 5", rationale="New price"
    )
    [proposal] = patches([issue], [change], files)
    assert proposal["diff"].endswith(
        "-price = 4\n\\ No newline at end of file\n+price = 5\n\\ No newline at end of file\n"
    )


def test_patch_gate_only_accepts_unique_verified_replacements():
    files = {"cart.py": "values = []\nother = []\n"}
    issue = {"id": "a", "path": "cart.py", "line": 1, "title": "Example"}
    change = {"id": "a", "original": "[]", "replacement": "None", "rationale": ""}
    assert not patches([{**issue, "status": "Verified"}], [change], files)
    unique = {**change, "original": "values = []", "replacement": "values = None"}
    assert not patches([{**issue, "status": "Suspected"}], [unique], files)
    assert files["cart.py"].startswith("values = []")
