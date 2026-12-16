"""Regression checks from the v0.2.0-beta audit. Uses synthetic source only."""

import io

import pytest
from test_phase1 import Reviewer, audit, repair

from cybershell import chat, compare, engine, fixes, rules, semantics
from cybershell.snapshot import scan_entries, snapshot
from cybershell.store import Store

LIB = "def price(cents): return cents/100\n"
CALLS = "from lib import price\nprice(10)\nprice()\n"
LOOP = "for x in [1]: price()"
CORRECT = "price(100)"
DEFAULT = "def total(items=[]):\n    return sum(items)\n"
BAD_REPAIR = "def total(items=None):\n    items = items or await load_items()"
GOOD_REPAIR = "def total(items=None):\n    items = items or []"


def quick(files):
    entries = [(p, lambda s=s: io.BytesIO(s.encode())) for p, s in files.items()]
    return compare.quick(scan_entries(entries, comparison=True))


def diff(change):
    def snapshot(text):
        return quick({"lib.py": LIB, "main.py": text})

    return compare.compare(
        snapshot(CALLS), snapshot(CALLS.replace("price()", change)), "Low"
    )


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "store"
    repo.mkdir()
    db = Store(":memory:")
    db.put("project", "sample", dict(id="sample", name="Store", path=str(repo)))
    try:
        yield db, repo
    finally:
        db.db.close()


def test_real_correction_is_resolved():
    result = diff(CORRECT)
    assert result["state"] == "Passed"
    assert len(result["groups"]["resolved"]) == 1


def test_bad_call_inside_loop_is_not_resolved():
    result = diff(LOOP)
    assert result["state"] != "Passed" and not result["groups"]["resolved"], (
        result["state"],
        result["groups"],
    )


def test_incremental_does_not_claim_a_resolution_when_coverage_drops(project):
    db, repo = project
    (repo / "lib.py").write_text(LIB, encoding="utf8")
    caller = repo / "main.py"
    caller.write_text(CALLS, encoding="utf8")
    assert len(audit(db)["findings"]) == 1
    caller.write_text(CALLS.replace("price()", LOOP), encoding="utf8")
    result = audit(db, incremental=True)
    assert result["delta"]["resolved"] == 0, result["delta"]


def staged_patch(project, code, title, original, replacement, library=None):
    db, repo = project
    if library is not None:
        (repo / "lib.py").write_text(library, encoding="utf8")
    path = repo / "main.py"
    path.write_text(code, encoding="utf8")
    run = audit(db)
    reviewer = Reviewer()
    reviewer.original, reviewer.after = original, replacement
    attempt = repair(db, run, reviewer, title)
    assert path.read_text(encoding="utf8") == code
    return [p["state"] for p in attempt["patches"]]


def test_pending_repair_for_actual_correction(project):
    states = staged_patch(
        project,
        DEFAULT,
        "Mutable default argument",
        DEFAULT.splitlines()[0],
        GOOD_REPAIR,
    )
    assert states == ["Pending"]


def test_repair_does_not_clear_a_call_moved_into_a_loop(project):
    states = staged_patch(project, CALLS, rules.BAD_CALL.title, "price()", LOOP, LIB)
    assert "Pending" not in states, states


def test_python_compiler_rejects_the_candidate_before_approval(project):
    original = DEFAULT.splitlines()[0]
    with pytest.raises(SyntaxError):
        compile(DEFAULT.replace(original, BAD_REPAIR), "main.py", "exec")
    states = staged_patch(
        project, DEFAULT, "Mutable default argument", original, BAD_REPAIR
    )
    assert "Pending" not in states, states


@pytest.mark.parametrize(
    "code",
    [
        "return 3",
        "def f(x,x): return x",
        "def f():\n    if ready: break",
        "def f():\n    result = await load()",
    ],
)
def test_quick_reports_compile_time_errors(code):
    with pytest.raises(SyntaxError):
        compile(code, "main.py", "exec")
    result = quick({"main.py": code})
    assert result["state"] != "Completed" or result["findings"], code


def test_supported_files_are_not_lost_to_name_filters():
    data = '{"a":1,"a":2}'
    view = "export const cart = {a: 1, a: 2};"
    files = {
        "ui/labels.json": data,
        "ui/comparison.json": data,
        "pages/items/[id].tsx": view,
        "app/(store)/cart/page.tsx": view,
    }
    result = quick({**files, "ui/standard.json": data})
    missing = set(files) - {i["path"] for i in result["findings"]}
    assert not missing, sorted(missing)


def test_outside_edit_is_marked_changed_or_unverified_in_chat(project):
    db, repo = project
    path = repo / "main.py"
    path.write_text(DEFAULT, encoding="utf8")
    run = audit(db)
    path.write_text(
        DEFAULT.replace(DEFAULT.splitlines()[0], GOOD_REPAIR), encoding="utf8"
    )
    with pytest.raises(ValueError, match="Source changed"):
        fixes.current(db, run)
    preview = chat.preview(db, "latest")[0]["context"]
    assert preview["reports"][0]["sourceChanged"] is True
    assert preview["findings"][0]["sourceChanged"] is True
    assert chat.preview(db, run["id"])[0]["sourceStatus"]["changed"] == 1
    audit(db)
    fresh = chat.preview(db, "latest")[0]["context"]
    assert fresh["reports"][0]["sourceChanged"] is False and not fresh["active"]


@pytest.mark.parametrize(
    "call", ["price(*args)", "try:\n    price()\nexcept OSError: pass", LOOP]
)
def test_import_coverage_survives_a_second_run(project, call):
    db, repo = project
    (repo / "lib.py").write_text(LIB)
    app = repo / "app.py"
    app.write_text(CALLS)
    base = audit(db)
    app.write_text(CALLS.replace("price()", call))
    for incremental in [True, False]:
        result = audit(db, incremental=incremental)
        assert result["state"] == "Partial"
        assert result["delta"]["resolved"] == 0
    app.write_text(CALLS.replace("price()", CORRECT))
    assert audit(db)["state"] == "Completed"
    issue = dict(base["findings"][0], status="Verified")
    proposal = dict(
        id=issue["id"], original="price()", replacement=call, rationale="test"
    )
    assert not engine.patches([issue], [proposal], {"lib.py": LIB, "app.py": CALLS})


@pytest.mark.parametrize(
    "prefix,name",
    [
        ("from lib import price as p\n", "p"),
        ("import lib as shop\n", "shop.price"),
        ("from lib import price\np = price\n", "p"),
    ],
)
def test_unchecked_alias_cannot_hide_behind_valid_call(prefix, name):
    top = prefix + name + "(10)\n"

    def read(end):
        return quick({"lib.py": LIB, "app.py": top + end})

    before = read(name + "()")
    result = compare.compare(before, read("for n in [1]: " + name + "()"))
    assert result["state"] == "Inconclusive"
    assert result["groups"]["unconfirmed"]
    assert compare.compare(before, read(name + "(42)"))["state"] == "Passed"


def test_legacy_coverage_and_existing_dynamic_call():
    mixed = {"f": {"checked": 1, "unknown": 1}}
    assert semantics.lost_binding({"f": True}, mixed)
    assert not semantics.lost_binding(mixed, mixed)
    assert not semantics.lost_binding({"f": True}, {})
    assert semantics.lost_binding(mixed, {"f": {"checked": 1, "unknown": 2}})


def test_masked_compiler_diagnostic_and_deep_repair():
    r = quick({"app.py": "password='example-mask'\ndef f(maskedArg,maskedArg): pass"})
    assert any(item["rule"] == "Python syntax error" for item in r["findings"])
    assert "maskedArg" not in str(r)
    f = dict(
        id="one",
        line=1,
        status="Verified",
        path="app.py",
        title="Mutable default argument",
    )
    change = dict(
        id="one",
        original=DEFAULT.splitlines()[0],
        replacement=BAD_REPAIR,
        rationale="test",
    )
    assert not engine.patches([f], [change], {"app.py": DEFAULT})
    assert engine.patches(
        [f], [dict(change, replacement=GOOD_REPAIR)], {"app.py": DEFAULT}
    )


def test_local_scope_matches_fingerprints_and_keeps_excluded_names_private(tmp_path):
    for name in [
        "labels.json",
        "comparison.json",
        "[id].tsx",
        "(store).ts",
        "secrets.json",
        ".hidden.ts",
        "huge.js",
        "bad!.js",
        "skip.js",
    ]:
        (tmp_path / name).write_text("x" * 200001 if name == "huge.js" else "{}")
    (tmp_path / ".gitignore").write_text("skip.js\n")
    disk = {}
    files, _, summary = snapshot(tmp_path, disk_hashes=disk)
    assert set(files) == {"labels.json", "comparison.json", "[id].tsx", "(store).ts"}
    assert summary["skipped"] == sum(summary["exclusions"].values()) == 6
    assert "secrets.json" not in str(summary)
    assert snapshot(tmp_path, hashes_only=True) == disk
    (tmp_path / "comparison.json").unlink()
    assert snapshot(tmp_path, hashes_only=True) != disk


def test_coverage_does_not_follow_equal_totals_across_branches():
    before = quick({"lib.py": LIB, "app.py": CALLS + "for x in [1]: price(10)"})
    after = quick(
        {"lib.py": LIB, "app.py": CALLS.replace("price()", "price(10)") + LOOP}
    )
    diff = compare.compare(before, after)
    assert diff["state"] == "Inconclusive" and diff["groups"]["unconfirmed"]


def test_empty_or_removed_workspace_does_not_show_a_clean_chat(project):
    db, repo = project
    p = repo / "app.py"
    p.write_text(DEFAULT)
    run = audit(db)
    p.unlink()
    status = chat.preview(db, run["id"])[0]
    assert status["sourceStatus"]["changed"] == 1
    repo.rmdir()
    assert chat.preview(db, run["id"])[0]["sourceStatus"]["unknown"] == 1
