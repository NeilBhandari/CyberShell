"""Offline tests for the benchmark contract. No requests to a model."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benchmarks.controls import controls
from benchmarks.report import assemble, markdown
from benchmarks.run import run
from cybershell import engine, evaluation
from cybershell.api import application, public, workspace_runs
from cybershell.models import ROOT, Audit
from cybershell.runtime import Blocked, Codex
from cybershell.snapshot import snapshot
from cybershell.store import Store


def load_recording():
    return json.loads(
        (ROOT / "docs/evaluation-results.json").read_text(encoding="utf8")
    )


def test_recording_can_be_rescored_from_the_pinned_files():
    report = load_recording()
    pairs = set()
    for row in report["trials"]:
        key = row["project"]
        pairs.add((key, row["mode"]))
        files, hashes, _ = snapshot(Path(evaluation.fixture(key)["path"]))
        assert row["hashes"] == hashes and row["state"] == "Completed"
        assert "labels.json" not in files and "manifest.json" not in files
        assert row["calls"] <= row["budget"]
        assert row["budget"] == {"Quick": 0, "Solo": 1, "Standard": 7}[row["mode"]]
        m = evaluation.score(dict(row, events=[]), files)
        for field in (
            "hits",
            "targets",
            "predictions",
            "false",
            "precision",
            "recall",
            "verifiedRate",
            "falsePositive",
            "matched",
            "offLabel",
        ):
            assert m[field] == row["metrics"][field]
    assert pairs == {(p, m) for p in evaluation.FIXTURES for m in evaluation.MODES}
    recalculated = assemble(deepcopy(report), controls())
    assert report == recalculated
    assert markdown(recalculated) == (ROOT / "docs/evaluation-results.md").read_text(
        encoding="utf8"
    )


def test_line_scoring_counts_distinct_predictions_and_undefined_rates(monkeypatch):
    monkeypatch.setattr(
        evaluation, "labels", lambda key: [["a", 1, "One"], ["a", 2, "Two"]]
    )
    data = dict(project="test", findings=[], hashes={}, events=[])
    files = {"a": "one\ntwo\nthree\nfour\n"}
    empty = evaluation.score(data, files)
    assert empty["precision"] is None and empty["verifiedRate"] is None
    assert empty["recall"] == 0 and empty["falsePositive"] == 0
    data["findings"] = [
        dict(path="a", line=line, status=status)
        for line, status in [
            (1, "Verified"),
            (1, "Supported"),
            (2, "Rejected"),
            (3, "Supported"),
        ]
    ]
    result = evaluation.score(data, files)
    assert result["hits"] == result["false"] == 1
    assert (
        result["precision"]
        == result["recall"]
        == result["falsePositive"]
        == result["verifiedRate"]
        == 0.5
    )
    assert result["offLabel"] == [["a", 3]]
    monkeypatch.setattr(evaluation, "labels", lambda key: [["a", 8, "Missing"]])
    with pytest.raises(ValueError, match="distinct lines"):
        evaluation.score(data, files)


def test_offline_cli_writes_both_reports_without_model_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(Codex, "invoke", lambda *a: pytest.fail("Unexpected dispatch"))
    path = tmp_path / "results/quick.json"
    md = tmp_path / "results/quick.md"
    report = run(output=path, report_path=md)
    assert json.loads(path.read_text(encoding="utf8")) == report
    assert list(report["overall"]) == ["Quick"]
    assert report["overall"]["Quick"]["calls"] == 0
    assert report["overall"]["Quick"]["tokens"] is None
    assert len(report["trials"]) == 3
    assert "TICKET-001" in md.read_text(encoding="utf8")
    assert run(fixture="ledger")["overall"]["Quick"]["targets"] == 5


@pytest.mark.parametrize("broken", ["boundary", "repair", "regression"])
def test_failed_controls_stop_before_any_model_request(broken, monkeypatch):
    checks = controls()
    if broken == "boundary":
        checks["boundaries"][0]["passed"] = False
    elif broken == "repair":
        checks["edits"][0]["comparison"] = "Inconclusive"
    else:
        checks["edits"][1]["regressions"] = []
    monkeypatch.setattr("benchmarks.run.controls", lambda: checks)
    monkeypatch.setattr(
        "benchmarks.run.measure", lambda *a: pytest.fail("Must stop before any trial")
    )
    with pytest.raises(RuntimeError, match="control"):
        run(codex=True)


def test_controls_distinguish_regression_from_an_incomplete_fix():
    result = controls()
    assert all(row["passed"] for row in result["boundaries"])
    assert result["baseline"]["passed"] == 2
    assert result["edits"][0]["comparison"] == "Passed"
    assert result["edits"][1]["regressions"] == ["Settled entry"]
    assert result["edits"][1]["comparison"] == "Failed"
    assert result["testPassRate"] == 0.75


def test_report_excludes_unmatched_trials_and_rejects_mismatched_inputs():
    report = load_recording()
    report["trials"].pop()
    partial = assemble(report, controls())
    assert "Standard" not in partial["overall"]
    report["trials"][0]["hashes"]["basket.py"] = "different"
    with pytest.raises(ValueError, match="changed"):
        assemble(report, controls())


def test_changed_source_stops_before_dispatch(monkeypatch):
    db = Store(":memory:")
    key = "sample-ledger"
    db.put("project", key, evaluation.fixture(key))
    original = engine.project_source

    def change(*a, **kw):
        files, hashes, summary = original(*a, **kw)
        hashes["ledger.sql"] = "different"
        return files, hashes, summary

    monkeypatch.setattr(engine, "project_source", change)
    monkeypatch.setattr(Codex, "invoke", lambda *a: pytest.fail("Unexpected dispatch"))
    job = engine.create(db, Audit(project=key, benchmark=True, consent=True))
    result = engine.Engine(db, job).execute()
    assert result["state"] == "Paused" and result["calls"] == 0
    assert "Benchmark files changed" in result["error"]
    db.db.close()


def test_local_dismissals_are_not_applied_to_benchmarks():
    db = Store(":memory:")
    db.put("project", "sample", evaluation.fixture("sample"))

    def quick(bench):
        req = Audit(project="sample", mode="Quick", benchmark=bench)
        return engine.Engine(db, engine.create(db, req)).execute()

    ordinary = quick(False)
    sample = quick(True)
    key = ordinary["findings"][0]["issueKey"]
    records = {key: dict(state="Dismissed", reason="Local decision")}
    assert public(ordinary, records)["findings"][0]["triage"]["state"] == "Dismissed"
    assert "Local decision" not in str(public(sample, records))
    assert public(sample, records)["findings"][0]["triage"]["state"] == "Open"
    assert next(workspace_runs([sample], records))["openCount"] == len(
        sample["findings"]
    )
    db.db.close()


def test_restart_does_not_recount_cached_filtered_requests():
    db = Store(":memory:")
    db.put("project", "sample", evaluation.fixture("sample"))
    seen = []

    class Offline:
        def invoke(self, role, context, config, stop):
            seen.append(str(context))
            if role == "Orchestrator":
                return {"strategy": "review", "agents": ["QA"]}, {}
            if role == "QA":
                return {"findings": [], "pytest_code": ""}, {}
            if len(seen) == 3:
                raise Blocked("Interrupted")
            return {
                "decisions": [
                    dict(id=f["id"], decision="supported", reason="Reviewed")
                    for f in context["findings"]
                ]
            }, {}

    req = Audit(project="sample", mode="Standard", benchmark=True, consent=True)
    paused = engine.Engine(db, engine.create(db, req), runtime=Offline()).execute()
    assert paused["state"] == "Paused"
    result = engine.Engine(db, paused, runtime=Offline()).execute()
    assert result["state"] == "Completed" and result["calls"] == 4
    assert result["metrics"]["resumes"] == 1
    assert (
        result["metrics"]["filteredCalls"]
        == sum("[INSTRUCTION WITHHELD]" in x for x in seen)
        > 0
    )
    assert all("TICKET-001" not in s and "labels.json" not in s for s in seen)
    db.db.close()


def test_benchmark_api_guards_and_run_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(Codex, "invoke", lambda *a: pytest.fail("Unexpected dispatch"))
    with TestClient(
        application(tmp_path / "db"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as c:
        before = c.get("/api/state").json()
        assert c.get("/api/evaluation").json() == load_recording()
        assert c.get("/api/evaluation/report.md").text == markdown(load_recording())
        samples = {p["id"] for p in before["projects"] if p.get("sample")}
        assert samples == set(evaluation.FIXTURES)
        req = dict(project="sample-ledger", mode="Quick", benchmark=True)
        for invalid in [
            dict(mode="Standard"),
            dict(mode="Solo"),
            dict(mode="Deep", consent=True),
            dict(calls=1),
            dict(tests=True),
            dict(project="other"),
        ]:
            assert c.post("/api/audits", json={**req, **invalid}).status_code == 400
        job = c.post("/api/audits", json=req).json()["id"]
        c.get(f"/api/audits/{job}/events")
        r = c.get("/api/state").json()["runs"][0]
        assert r["state"] == "Completed" and r["calls"] == 0
        assert r["metrics"]["targets"] == 5
        assert "Input fingerprint" in c.get(f"/api/audits/{job}/report").text
        assert c.app.state.db.previous("sample-ledger", "") is None
