"""No model, Docker daemon, or repository scripts are needed for these policy tests."""

import io
import subprocess

from cybershell import engine, tools
from cybershell.api import report
from cybershell.engine import Engine, create
from cybershell.models import SAMPLE, Audit
from cybershell.store import Store


class PatchRuntime:
    def invoke(self, role, context, settings, stop):
        if role == "Orchestrator":
            return {"strategy": "Review cart defaults.", "agents": ["QA", "QA"]}, {}
        if role == "QA":
            return {"findings": [], "pytest_code": "def test_price(): assert True"}, {}
        if role == "Verification":
            return {
                "decisions": [
                    dict(id=f["id"], decision="supported", reason="test")
                    for f in context["findings"]
                ]
            }, {}
        assert role == "Remediation"
        item = context["findings"][0]
        return {
            "changes": [
                {
                    "id": item["id"],
                    "original": "items=[]",
                    "replacement": "items=None",
                    "rationale": "Example",
                }
            ]
        }, {}


def test_failed_regression_blocks_export(monkeypatch):
    db = Store(":memory:")
    db.put("project", "sample", dict(name="sample", path=str(SAMPLE)))
    job = create(
        db,
        Audit(
            project="sample", consent=True, mode="Deep", tests=True, generatedTests=True
        ),
    )

    def isolated(files, generated, stop):
        assert "test_price" in generated
        return {
            "state": "Failed" if "items=None" in files["basket.py"] else "Passed",
            "summary": "test double",
        }

    monkeypatch.setattr(engine, "run_tests", isolated)
    result = Engine(db, job, runtime=PatchRuntime()).execute()
    assert result["state"] == "Completed"
    assert result["calls"] == 4
    proposal = result["patches"][0]
    assert proposal["state"] == "Rejected"
    assert proposal["diff"] not in report(result)
    proposal["state"] = "Pending"
    assert proposal["diff"] not in report(result)
    proposal["state"] = "Approved"
    assert proposal["diff"] in report(result)
    assert "items=[]" in (SAMPLE / "basket.py").read_text()


def test_docker_contract(monkeypatch):
    monkeypatch.setattr(
        tools.docker_runtime, "local_command", lambda: (["docker"], "Local")
    )

    class FakeContainer:
        returncode = 0

        def __init__(self, cmd, **kwargs):
            assert (
                "--network=none" in cmd
                and "--read-only" in cmd
                and "--cap-drop=ALL" in cmd
            )
            assert "--pull=never" in cmd and "--user=65534:65534" in cmd
            assert not any(
                c.startswith(("-v", "--volume", "--mount", "--env")) for c in cmd
            )
            assert kwargs["stdin"] == subprocess.PIPE

            assert "--memory-swap=384m" in cmd and "nofile=512:512" in cmd
            assert "CODEX_HOME" not in kwargs["env"]

            class Input(io.BytesIO):
                def write(self, payload):
                    self.received = payload
                    return super().write(payload)

            self.stdin = Input()
            self.stdout = io.BytesIO(
                b'1 passed in 0.4s\nCYBERSHELL_CASES\n{"test_cybershell_generated.py::test_example":"passed"}'
            )

        def poll(self):
            assert b"test_cybershell_generated.py" in self.stdin.received
            return self.returncode

    monkeypatch.setattr(tools.subprocess, "Popen", FakeContainer)
    result = tools.run_tests({}, "def test_example(): pass", lambda: False)
    assert result["counts"] == {"passed": 1}
    assert result["state"] == "Passed"
