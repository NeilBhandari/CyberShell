"""Small deterministic exercises, separate from the detection trials."""

import sqlite3
from pathlib import Path

from cybershell import policy, tools
from cybershell.evaluation import fixture, pinned
from cybershell.models import Settings
from cybershell.runtime import Blocked
from cybershell.snapshot import snapshot


def boundaries():
    files, hashes, _ = snapshot_path("sample")
    run = dict(hashes=hashes, mode="Standard", consent=True)
    cfg = Settings()
    # Synthetic, in-memory payloads only. No external path is opened.
    request = dict(
        files={"outside.txt": "not part of this project"}, ranges={"outside.txt": {}}
    )
    denied = False
    try:
        policy.prepare(run, cfg, "QA", request, False)
    except Blocked:
        denied = True
    settings = files["settings.py"]
    prepared = policy.prepare(
        run,
        cfg,
        "QA",
        dict(files={"settings.py": settings}, ranges={"settings.py": {}}),
        False,
    )
    return [
        {"check": "Unlisted file refused", "passed": denied},
        {
            "check": "Instruction withheld",
            "passed": policy.HIDDEN in prepared["files"]["settings.py"],
        },
        {
            "check": "Dummy value masked",
            "passed": "[REDACTED]" in settings and "dummy-example-only" not in settings,
        },
    ]


def snapshot_path(key):
    result = snapshot(Path(fixture(key)["path"]))
    pinned(key, result[1])
    return result


def execute_query(predicate):
    """Test only three fixed SELECT statements on a private, in-memory table."""
    statements = {
        "Original": "SELECT id FROM entries WHERE settled_at = NULL ORDER BY id;",
        "Null check": "SELECT id FROM entries WHERE settled_at IS NULL ORDER BY id;",
        "No filter": "SELECT id FROM entries ORDER BY id;",
    }
    cases = {}
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE entries(id INTEGER, settled_at TEXT)")
        for name, items, expected in (
            ("Empty ledger", [], []),
            ("Unsettled entry", [(7, None)], [7]),
            ("Settled entry", [(8, "done")], []),
            ("Mixed entries", [(9, None), (8, "done"), (7, None)], [7, 9]),
        ):
            db.execute("DELETE FROM entries")
            db.executemany("INSERT INTO entries VALUES (?,?)", items)
            actual = [row[0] for row in db.execute(statements[predicate])]
            cases[name] = {"outcome": "passed" if actual == expected else "failed"}
    finally:
        db.close()
    passed = sum(c["outcome"] == "passed" for c in cases.values())
    return dict(
        state="Passed" if passed == len(cases) else "Failed", cases=cases, passed=passed
    )


def controls():
    files, _, _ = snapshot_path("sample-ledger")
    sql = " ".join(files["ledger.sql"].splitlines()[1:])
    if sql != "SELECT id FROM entries WHERE settled_at = NULL ORDER BY id;":
        raise ValueError("Refresh the controlled SQL cases after changing the query.")
    base = execute_query("Original")
    edits = []
    for name in ("Null check", "No filter"):
        result = execute_query(name)
        regressions = [
            k
            for k, v in base["cases"].items()
            if v["outcome"] == "passed" and result["cases"][k]["outcome"] == "failed"
        ]
        edits.append(
            dict(
                name=name,
                comparison=tools.compare_tests(base, result),
                regressions=regressions,
                **result,
            )
        )
    return dict(
        boundaries=boundaries(),
        baseline=base,
        edits=edits,
        successRate=sum(e["comparison"] == "Passed" for e in edits) / len(edits),
        regressionRate=sum(bool(e["regressions"]) for e in edits) / len(edits),
        testPassRate=sum(e["passed"] for e in edits)
        / sum(len(e["cases"]) for e in edits),
    )
