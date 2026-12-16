"""Phase 10 regression suite. No model access, repository execution or network."""

import io
import json

import pytest
from test_phase1 import Reviewer, audit, repair

from benchmarks import accuracy, reviewers
from cybershell import compare, engine, evaluation, rules, semantics
from cybershell.models import Audit
from cybershell.snapshot import analyze, scan_entries
from cybershell.store import Store


def titles(source, **extra):
    p = semantics.Project({"main.py": source, **extra})
    return [f["title"] for f in p.check("main.py")]


@pytest.mark.parametrize(
    "src",
    [
        "x = None\nif x is not None: x.upper()",
        "x = None\nx is None or x.foo()",
        "x = None\nx is not None and x.foo()",
        "def f(x):\n if x is None or not x.valid(): return\n return x.foo()",
        "def f():\n x = 0\n if x == 0: return 0\n return 1/x",
        "def f():\n x=0\n return 2/x if 0 != x else 0",
        "x = 0\nif flag: x = 1\nprint(5/x)",
        "x = None\nx = obj\nx.run()",
        "x = 'check'\nprint(x[-5])",
        "def f():\n return\n x=None\n x.bad()",
        "x=0\nfor x in xs: pass\nprint(1/x)",
        "x=0\nprint('value: %d' % x)",
    ],
)
def test_avoid_speculation(src):
    assert not titles(src)


@pytest.mark.parametrize(
    ("src", "which"),
    [
        ("def f(x):\n if x is not None: return\n return x.strip()", rules.NONE_USE),
        ("if flag: x=None\nelse: x=None\nx.foo()", rules.NONE_USE),
        ("def f(x):\n if x is None and x.valid(): return x", rules.NONE_USE),
        ("zero=0\nscale=-zero\nprint(3//scale)", rules.ZERO_OPERAND),
        ("key='abc'\nprint(key[-4])", rules.BAD_INDEX),
        ("items=(1,2)\nitems[2]", rules.BAD_INDEX),
        ("class A:\n def f(self):\n  x='3'\n  return x + 2", rules.MIXED_ADD),
    ],
)
def test_flow(src, which):
    assert titles(src) == [which.title]


def test_bounded_expressions_and_fact_limit():
    assert titles("x=" + "-" * 60 + "0\nprint(3/x)") == [rules.ZERO_OPERAND.title]
    index = semantics.Project({"x.py": "\n".join(f"v{n}=0" for n in range(520))})
    index.check("x.py")
    assert index.incomplete == {"x.py"}


def test_import_aliases_argument_binding_and_shadowing():
    lib = {"lib.py": "def f(x,/,y=1,*,flag): pass"}
    for args in ["", "x=1,flag=True", "1", "1,2,3,flag=True", "1,flag=False,mystery=1"]:
        assert titles(f"from lib import f as g\ng({args})", **lib) == [
            rules.BAD_CALL.title
        ]
    for statement in [
        "g(3,flag=True)",
        "g(*args)",
        "g(**opts)",
        "g=mock\ng()",
        "def h(g): g()",
    ]:
        assert not titles("from lib import f as g\n" + statement, **lib)
    assert titles("import lib as a\nb=a.f\nb()", **lib) == [rules.BAD_CALL.title]
    for src in [
        "@decorator\ndef f(x): pass",
        "def f(x): pass\nf=custom",
        "def f(x): pass\ndef f(): pass",
    ]:
        assert not titles("from lib import f\nf()", **{"lib.py": src})


def summary(files):
    return compare.quick(
        scan_entries(
            [
                (p, lambda text=text: io.BytesIO(text.encode()))
                for p, text in files.items()
            ],
            comparison=True,
        )
    )


@pytest.mark.parametrize(
    "after",
    [
        "def renamed(x): pass",
        "@wrapper\ndef f(x): pass",
        "def f(x): pass\npassword='dummy-example-only'",
        "def f(",
    ],
)
def test_lost_check_is_not_a_resolution(after):
    files = {"app.py": "from lib import f\nf()", "lib.py": "def f(x): pass"}
    original = summary(files)
    changed = summary({**files, "lib.py": after})
    diff = compare.compare(original, changed)
    assert diff["state"] != "Passed"
    assert not diff["groups"]["resolved"] and diff["groups"]["unconfirmed"]
    assert "dummy-example-only" not in json.dumps(diff)
    assert (
        compare.compare(original, summary({**files, "lib.py": "def f(x=1): pass"}))[
            "state"
        ]
        == "Passed"
    )


@pytest.fixture
def project(tmp_path):
    db = Store(":memory:")
    db.put("project", "sample", dict(id="sample", name="Tiny", path=str(tmp_path)))
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/app.py").write_text("from .lib import f as g\ng()\n")
    (tmp_path / "pkg/lib.py").write_text("def f(x=[]): return x\n")
    (tmp_path / "other.py").write_text("pass\n")
    yield db
    db.db.close()


@pytest.mark.parametrize("change", ["delete", "rename", "mask"])
def test_incremental_rechecks_callers_and_reports_missing_evidence(
    project, tmp_path, change
):
    db = project
    lib = tmp_path / "pkg/lib.py"
    audit(db)
    lib.write_text("def f(x): return x\n")
    changed = audit(db, incremental=True)
    assert changed["state"] == "Completed"
    assert changed["architecture"]["inScope"] == 2
    assert changed["coverage"]["other.py"] == "Unchanged"
    assert [(x["title"], x["path"]) for x in changed["findings"]] == [
        (rules.BAD_CALL.title, "pkg/app.py")
    ]
    if change == "delete":
        lib.unlink()
    elif change == "mask":
        lib.write_text("def f(x): return x\npassword='dummy-example-only'\n")
    else:
        lib.write_text("def renamed(x): return x\n")
    result = audit(db, incremental=True)
    assert result["state"] == "Partial"
    assert result["delta"]["resolved"] == 0 and result["delta"]["unconfirmed"] == 1
    assert result["coverage"]["pkg/app.py"].startswith("Python checks incomplete")
    repeated = audit(db)
    assert repeated["state"] == "Partial"
    lib.write_text("def f(x=1): return x\n")
    assert audit(db)["state"] == "Completed"


@pytest.mark.parametrize(
    "replacement", ["def f(x):", "def removed(x=None):", "def f(x=None):"]
)
def test_both_repair_paths_check_the_callers(project, tmp_path, replacement):
    parent = audit(project)
    agent = Reviewer()
    agent.original = "def f(x=[]):"
    agent.after = replacement
    fix = repair(project, parent, agent, "Mutable default argument")
    accepted = replacement == "def f(x=None):"
    assert fix["patches"][0]["state"] == ("Pending" if accepted else "Rejected")
    assert (tmp_path / "pkg/lib.py").read_text() == "def f(x=[]): return x\n"
    if replacement == "def f(x):":
        problem = fix["findings"][0]
        assert (
            problem["path"] == "pkg/app.py" and problem["title"] == rules.BAD_CALL.title
        )
        assert problem["afterFix"]["issue"] == fix["fix"]["issue"]
        assert agent.seen["Remediation"]["checksAfter"][0]["path"] == "pkg/app.py"
    source = {
        p.relative_to(tmp_path).as_posix(): p.read_text()
        for p in tmp_path.rglob("*.py")
    }
    issue = dict(parent["findings"][0], status="Verified")
    changes = [
        dict(
            id=issue["id"],
            original=agent.original,
            replacement=replacement,
            rationale="No mutable default",
        )
    ]
    assert bool(engine.patches([issue], changes, source)) == accepted


def test_targeted_syntax_repair_and_caller(project, tmp_path):
    text = "def f(x=None) return x"
    (tmp_path / "pkg/lib.py").write_text(text)
    initial = audit(project)
    assert initial["state"] in ("Partial", "Completed")
    for replacement, valid in [
        ("def f(x): return x", False),
        ("def f(x=None): return x", True),
    ]:
        issue = dict(
            next(i for i in initial["findings"] if i["title"] == "Python syntax error"),
            status="Verified",
        )
        change = dict(
            id=issue["id"], original=text, replacement=replacement, rationale="syntax"
        )
        paths = {
            p.relative_to(tmp_path).as_posix(): p.read_text()
            for p in tmp_path.rglob("*.py")
        }
        assert bool(engine.patches([issue], [change], paths)) == valid
    (tmp_path / "pkg/app.py").unlink()
    parent = audit(project)
    agent = Reviewer()
    agent.original = text
    agent.after = "def f(x=None): return x"
    result = repair(project, parent, agent, "Python syntax error")
    assert result["patches"][0]["state"] == "Pending"


@pytest.mark.parametrize(
    "replacement",
    [
        "from lib import other\nother()",
        "from lib import f\nfor i in xs: f()",
        "from lib import f\nf(*args)",
    ],
)
def test_losing_caller_coverage_does_not_clear_a_rule(replacement):
    files = {"app.py": "from lib import f\nf()", "lib.py": "def f(x): pass"}
    before = summary(files)
    diff = compare.compare(before, summary({**files, "app.py": replacement}))
    assert diff["state"] == "Inconclusive"
    assert diff["groups"]["unconfirmed"]
    issue = dict(
        path="app.py", id="one", line=2, title=rules.BAD_CALL.title, status="Verified"
    )

    def patch(text):
        return engine.patches(
            [issue],
            [
                dict(
                    id="one",
                    original=files["app.py"],
                    replacement=text,
                    rationale="repair",
                )
            ],
            files,
        )

    assert not patch(replacement)
    assert patch("from lib import f\nf(1)")


def test_java_scope_and_return_type():
    def caught(body):
        return any(
            i["title"] == rules.TRUNCATION.title
            for i in analyze("Cost.java", "class Cost { int n; " + body + " }")
        )

    assert caught("double f(int k) { if(k>1){return (n + 1)/k;} return 0; }")
    assert caught("double f(int k) { for(int i=0;i<4;i++){} return n/k; }")
    assert caught("int count(){return 3;} double f(int k) { return count()/k; }")
    assert not caught("double f(int k) { double n=4; return n/k; }")
    assert not caught("double f(double n) { return n/3; }")
    assert not caught("double f(int k) { return (double)n/k; }")


def test_paired_suite_reproduces_all_observations():
    report = accuracy.recorded()
    now = accuracy.run()
    assert report["baseline"]["summary"]["hits"] == 69
    assert now["summary"]["hits"] == 107 and now["summary"]["alarms"] == 0
    assert len(now["languages"]) == 10 and len(now["rows"]) == 120
    for observed, saved in zip(now["rows"], report["current"]["rows"], strict=True):
        assert dict(observed, ms=saved["ms"]) == saved
    now["languages"]["Python"]["hits"] += 1
    with pytest.raises(ValueError, match="language"):
        accuracy.validate(now)
    now["languages"]["Python"]["hits"] -= 1
    now["rows"][0]["hit"] = not now["rows"][0]["hit"]
    with pytest.raises(ValueError):
        accuracy.validate(now)


def test_pin_rejects_mutation(tmp_path, monkeypatch):
    (tmp_path / "cases.json").write_text("[]")
    monkeypatch.setattr(accuracy, "BASE", tmp_path)
    with pytest.raises(ValueError, match="pin"):
        accuracy.run()


def test_paired_recordings_are_reproducible_offline():
    data = reviewers.recorded()
    current = data["latest"]
    for row in current["rows"]:
        assert row["calls"] <= row["budget"]
        assert row["model"] == "gpt-6-luna" and row["effort"] == "low"
        assert all(u["provider"] == "chatgpt" for u in row["usage"])
        if row["mode"] == "Standard":
            assert all(
                set(x) == {"path", "line", "primary", "secondary"}
                for x in row["reviewTrace"]
            )
    r = current["result"]
    assert (r["totalUsage"]["calls"], r["totalUsage"]["tokens"]) == (19, 221143)
    assert (
        r["solo"]["score"]["hits"],
        r["before"]["hits"],
        r["primary"]["hits"],
        r["consensus"]["hits"],
    ) == (7, 11, 11, 11)
    assert r["paired"] == 15 and r["disagreements"] == 1
    assert r["second"]["tokens"] == 36118
    assert r["second"]["seconds"] == 19.557
    assert r["projects"][0]["splitVotes"][0]["path"] == "test_basket.py"
    old = data["historical"]["result"]
    assert old["consensus"] is None and old["disagreementRate"] is None
    assert old["primaryImpact"] == {"lost": 1, "removed": 1}


def test_paired_scoring_and_incomplete_costs():
    row = reviewers.recorded()["latest"]["rows"][1]
    path, line, _ = evaluation.labels(row["project"])[0]
    row["reviewTrace"] = [
        dict(path=path, line=line, primary="reject", secondary="supported"),
        dict(path=path, line=line + 200, primary="reject", secondary="reject"),
    ]
    result = reviewers.evaluate([row], [1, 0, 2])
    assert result["secondImpact"] == dict(rescued=1, restoredOffLabel=0)
    assert result["primary"]["hits"] == 0 and result["consensus"]["hits"] == 1
    assert result["disagreementRate"] == 0.5
    usage = result["calls"]
    assert usage["usd"] == round(
        (usage["input"] - usage["cached"] + 2 * usage["output"]) / 1e6, 8
    )
    row["usage"][0].pop("input_tokens")
    assert reviewers.usage([row], prices=[1, 0, 2])["usd"] is None
    row["state"] = "Paused"
    incomplete = reviewers.evaluate([row])
    assert (
        incomplete["trials"] == 0 and incomplete["totalUsage"]["calls"] == row["calls"]
    )
    with pytest.raises(ValueError):
        reviewers.usage([], prices=[1, float("nan"), 0])


def test_paired_verdict_packets_are_independent():
    class Voter(Reviewer):
        def __init__(self):
            super().__init__()
            self.packets = []

        def invoke(self, role, context, config, stop):
            if role == "Verification":
                self.packets.append(json.loads(json.dumps(context)))
                votes = [
                    dict(
                        id=i["id"],
                        decision="reject" if len(self.packets) == 1 else "supported",
                        reason="private reason",
                    )
                    for i in context["findings"]
                ]
                context.clear()
                return dict(decisions=votes), {}
            return super().invoke(role, context, config, stop)

    db = Store(":memory:")
    try:
        db.put("project", "sample", evaluation.fixture("sample"))
        initial = engine.create(
            db, Audit(project="sample", mode="Standard", benchmark=True, consent=True)
        )
        initial["settings"]["secondary"] = dict(
            provider="ollama", model="test", effort="low"
        )
        voter = Voter()
        r = engine.Engine(db, initial, runtime=voter).execute()
        assert r["state"] == "Completed", r["error"]
        assert len(voter.packets) == 2 and voter.packets[0] == voter.packets[1]
        stats = r["reviewStats"]
        assert stats["disagreements"] == stats["paired"] > 0
        assert "private reason" not in json.dumps(r["reviewTrace"])
        assert all(f["status"] == "Needs review" for f in r["findings"])
    finally:
        db.db.close()
