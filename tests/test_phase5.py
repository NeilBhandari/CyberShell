"""Offline tests for task recovery, measurements and approval state."""

import pytest
from fastapi.testclient import TestClient

from cybershell import engine, tools
from cybershell.api import application
from cybershell.models import Audit
from cybershell.runtime import Blocked, Codex
from cybershell.store import Store


@pytest.fixture
def client(tmp_path):
    with TestClient(
        application(tmp_path / "workspace"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as c:
        yield c


def start(client):
    job = client.post(
        "/api/audits",
        json=dict(
            mode="Standard",
            calls=3,
            project="sample",
            consent=True,
            settingsVersion=client.get("/api/state").json()["settingsVersion"],
        ),
    )
    assert job.status_code == 200
    base = "/api/audits/" + job.json()["id"]
    client.get(base + "/events")
    return base


def current(client):
    return client.get("/api/state").json()["runs"][0]


def decisions(context):
    return {
        "decisions": [
            dict(id=f["id"], decision="supported", reason="Reviewed")
            for f in context["findings"]
        ]
    }


def test_retry_keeps_verification_budget(client, monkeypatch):
    calls = []

    def invoke(self, role, ctx, config, stop):
        calls.append(role)
        if role == "Orchestrator":
            return dict(strategy="Check sample", agents=["QA"]), {}
        if role == "QA":
            if calls.count(role) == 1:
                raise Blocked("Pause once")
            return dict(findings=[], pytest_code=""), {}
        assert role == "Verification"
        return decisions(ctx), {}

    monkeypatch.setattr(Codex, "invoke", invoke)
    base = start(client)
    paused = current(client)
    assert paused["state"] == "Paused"
    assert paused["calls"] == 2 and paused["resumeExtra"] == 1
    assert client.post(base + "/resume", json={"extra": 0}).status_code == 409
    assert current(client)["state"] == "Paused"
    assert client.post(base + "/resume", json={"extra": 1}).status_code == 200
    client.get(base + "/events")
    done = current(client)
    assert done["state"] == "Completed"
    assert calls == ["Orchestrator", "QA", "QA", "Verification"]
    assert next(t for t in done["tasks"] if t["name"] == "QA")["attempts"] == 2
    assert [m["attempt"] for m in done["usage"] if m["name"] == "QA"] == [2]


def test_rejected_response_usage_and_cancellation(client, monkeypatch):
    def invoke(self, role, ctx, config, stop):
        if role == "Orchestrator":
            return dict(strategy="Check dependencies", agents=["Dependency"]), {}
        assert role == "Dependency"
        return dict(findings=[], pytest_code="rejected text"), dict(
            input_tokens=100, output_tokens=60, raw="rejected text", model="wrong"
        )

    monkeypatch.setattr(Codex, "invoke", invoke)
    base = start(client)
    paused = current(client)
    assert paused["state"] == "Paused"
    assert paused["usage"][-1]["input_tokens"] == 100
    assert paused["usage"][-1]["output_tokens"] == 60
    assert paused["usage"][-1]["model"] != "wrong"
    assert "rejected text" not in str(paused)
    assert client.post(base + "/cancel", json={}).status_code == 200
    done = current(client)
    assert done["state"] == "Cancelled"
    assert (
        next(t for t in done["tasks"] if t["name"] == "Dependency")["state"]
        == "Cancelled"
    )


def test_second_regression_can_resume_without_changing_verification_evidence(
    tmp_path, monkeypatch
):
    for name in ["one.py", "two.py"]:
        (tmp_path / name).write_text("def add(items=[]):\n    return items\n")
    db = Store(":memory:")
    db.put("project", "local", dict(name="small", path=str(tmp_path)))
    roles = []

    class Offline:
        def invoke(self, role, ctx, config, stop):
            roles.append(role)
            if role == "Orchestrator":
                return dict(strategy="Check mutable defaults", agents=["QA"]), {}
            if role == "QA":
                return dict(findings=[], pytest_code=""), {}
            if role == "Verification":
                return decisions(ctx), {}
            assert role == "Remediation"
            return dict(
                changes=[
                    dict(
                        id=f["id"],
                        original="items=[]",
                        replacement="items=None",
                        rationale="Avoid sharing a list",
                    )
                    for f in ctx["findings"]
                ]
            ), {}

    attempts = []

    def tests(files, code, stop):
        attempts.append(sorted(k for k, v in files.items() if "items=None" in v))
        if len(attempts) == 3:
            raise Blocked("Runner interrupted")
        return tools.parse_tests(
            b'pytest\nCYBERSHELL_CASES\n{"test_defaults":"passed"}', 0
        )

    monkeypatch.setattr(engine, "run_tests", tests)
    run = engine.create(
        db, Audit(project="local", mode="Deep", tests=True, consent=True)
    )
    paused = engine.Engine(db, run, runtime=Offline()).execute()
    assert paused["state"] == "Paused" and paused["error"] == "Runner interrupted", (
        paused["error"]
    )
    assert engine.resume_extra(paused) == 0
    done = engine.Engine(db, db.get("run", run["id"]), runtime=Offline()).execute()
    assert done["state"] == "Completed", done["error"]
    assert len(attempts) == 4 and attempts[2] == attempts[3]
    assert roles == ["Orchestrator", "QA", "Verification", "Remediation"]
    assert [test["name"] for test in done["tests"]] == [
        "Baseline",
        "Regression 1",
        "Regression 2",
    ]
    db.db.close()
