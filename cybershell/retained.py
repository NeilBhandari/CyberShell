"""User-approved pytest reproducers stay outside the project and provider context."""

import ast
import time

from pydantic import Field

from .issues import FINISHED
from .models import Approval, Strict
from .snapshot import digest, redact


class Save(Strict):
    approved: Approval
    input: str = Field(min_length=1, max_length=300)
    expected: str = Field(min_length=1, max_length=300)


class Remove(Strict):
    confirm: Approval


def saved(db, project):
    return db.get("suites", project, [])


def keep(db, run, req):
    source = run.get("generated", "")
    if (
        not source
        or run["state"] not in FINISHED
        or run["benchmark"]
        or len(source) > 12010
    ):
        raise ValueError("Choose a finished review with generated test code.")
    if any(
        not s.strip() or redact(s) != s or "[REDACTED]" in s
        for s in (source, req.input, req.expected)
    ):
        raise ValueError("Remove masked or sensitive content first.")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError("Invalid test source.") from exc
    if not any(
        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name.startswith("test")
        for n in ast.walk(tree)
    ):
        raise ValueError("No pytest test function to retain.")
    key = digest(source)[:20]
    suites = saved(db, run["project"])
    if len(suites) >= 12 or any(v["id"] == key for v in suites):
        raise ValueError("Already saved or at the limit of 12 test files.")
    verified = [
        t
        for t in run["tests"][:1]
        if run.get("generatedTests") is True
        and t.get("generatedDigest") == digest(source)
        and t["state"] in {"Passed", "Failed"}
    ]
    outcomes = [
        c["outcome"]
        for t in verified
        for c in t.get("cases", {}).values()
        if c["name"].startswith("test_cybershell_generated.py::")
    ]
    entry = dict(
        id=key,
        audit=run["id"],
        approvedAt=time.time(),
        expectedCases=sorted(
            case_key(c)
            for t in verified
            for c in t.get("cases", {}).values()
            if c["name"].startswith("test_cybershell_generated.py::")
        ),
        input=req.input.strip(),
        expected=req.expected.strip(),
        source=source,
        observed="Failed"
        if "failed" in outcomes
        else "Passed"
        if outcomes and set(outcomes) == {"passed"}
        else "Unverified",
    )
    db.put("suites", run["project"], [*suites, entry])
    return entry


def selection(db, project, ids):
    existing = {t["id"]: t for t in saved(db, project)}
    if len(ids) != len(set(ids)) or any(i not in existing for i in ids):
        raise ValueError("Saved tests changed. Reopen the audit.")
    return [existing[i] for i in ids]


def inject(files, tests):
    result = files.copy()
    for t in tests:
        name = filename(t)
        if name in result:
            raise ValueError("A saved test conflicts with a repository file.")
        result[name] = t["source"]
    return result


def filename(t):
    return "test_cybershell_saved_" + t["id"] + ".py"


def case_key(case):
    return case.get("caseKey") or digest(case["name"].partition("::")[2])


def validate(output, tests):
    if output["state"] in ("Passed", "Failed"):
        for t in tests:
            outcomes = [
                c["outcome"]
                for c in output.get("cases", {}).values()
                if c["name"].startswith(filename(t) + "::")
            ]
            observed = sorted(
                case_key(c)
                for c in output.get("cases", {}).values()
                if c["name"].startswith(filename(t) + "::")
            )
            if (
                not outcomes
                or "skipped" in outcomes
                or (t.get("expectedCases") and t["expectedCases"] != observed)
            ):
                return dict(
                    state="Inconclusive",
                    summary="A saved regression test was missing or skipped.",
                )
    return output
