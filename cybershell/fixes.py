"""One finding, one isolated edit, checked before the user promotes it."""

from collections import Counter

from pydantic import Field

from . import issues, languages
from .dependencies import pin_error, version_allowed
from .engine import Engine, create, patch_checks, project_checks, unified
from .explanations import explanation
from .models import Approval, Audit, Strict
from .runtime import Blocked
from .snapshot import MANIFESTS, digest, project_source, redact
from .tools import compare_tests


class FixRequest(Strict):
    settingsVersion: str
    consent: Approval
    acknowledged: bool = False
    notes: str = Field(default="", max_length=1000)
    tests: bool = False


def is_dependency(item):
    return (
        item.get("role") == "Dependency"
        or item.get("path", "").split("/")[-1] in MANIFESTS
    )


def size(item):
    if item.get("role") == "Security" or "redacted" in item["title"].lower():
        return "Manual", "Check the original locally. Masked content cannot be edited."
    if is_dependency(item):
        if item.get("path", "").split("/")[-1] != "requirements.txt" or item.get(
            "unlocated"
        ):
            return "Manual", "Review this dependency and its lockfile manually."
        return (
            "Large",
            "Changing versions can affect the entire build. Specify the reviewed version.",
        )
    if item["severity"] in {"Critical", "High"} or item.get("status") not in {
        "Verified",
        "Fixed",
    }:
        return (
            "Large",
            "Confirm the intended behavior. This change may affect other callers.",
        )
    return "Small", "A localized change with a deterministic check."


def current(store, run):
    project = store.get("project", run["project"])
    files, hashes, summary = project_source(store, project)
    if hashes != run["hashes"] or any(
        project.get(k) != run.get(k) for k in ("head", "revision", "localVersion")
    ):
        raise ValueError("Source changed since this audit. Run a fresh audit first.")
    return project, files, summary


def start_fix(store, parent, issue, req):
    f = next((i for i in parent["findings"] if i["id"] == issue), None)
    if (
        not f
        or parent["benchmark"]
        or parent.get("fix")
        or parent["state"] != "Completed"
        or f["status"] in {"Rejected", "Fixed"}
    ):
        raise ValueError("Select an open finding from a completed audit.")
    if issues.status(store.get("issue", issues.key_for(parent, f), {}))["state"] in (
        "Dismissed",
        "Risk accepted",
    ):
        raise ValueError("Reopen this finding before requesting a fix.")
    if f.get("carriedFrom"):
        raise ValueError("Run a full audit before fixing a carried finding.")
    label, reason = size(f)
    if label == "Manual" or label == "Large" and not req.acknowledged:
        raise ValueError(reason)
    if is_dependency(f) and not version_allowed(req.notes.strip()):
        raise ValueError("Specify an exact reviewed version for this dependency.")
    cfg = store.settings()
    if not cfg.profiles["Remediation"].enabled:
        raise ValueError("Enable Remediation under Agents first.")
    project, files, _ = current(store, parent)
    src = files.get(f["path"], "")
    if not src or any(marker in src for marker in ("[REDACTED]", "\ufffd")):
        raise ValueError(
            "This file contains masked or undecodable text. Edit it locally."
        )
    run = create(
        store,
        Audit(
            project=project["id"],
            consent=True,
            tests=req.tests,
            calls=3 if cfg.secondary else 2,
        ),
        persist=False,
    )
    jobs = store.all("run")
    key = issues.key_for(parent, f)
    for job in jobs:
        info = job.get("fix")
        if (
            info
            and job["project"] == parent["project"]
            and (
                info.get("issueKey") == key
                or (info["audit"] == parent["id"] and info["issue"] == issue)
            )
            and (
                job["state"] == "Paused"
                or (
                    job["state"] == "Completed"
                    and any(p["state"] == "Pending" for p in job["patches"])
                )
            )
            and job.get("head") == parent.get("head")
            and job.get("revision") == parent.get("revision")
            and job.get("localVersion") == parent.get("localVersion")
            and job["hashes"] == parent["hashes"]
        ):
            raise ValueError(
                f"An existing fix needs review. Open audit {job['id']} before starting another."
            )
    prior = next(
        (
            job
            for job in jobs
            if job.get("fix")
            and job["fix"]["audit"] == parent["id"]
            and job["fix"]["issue"] == issue
            and job["state"] in ("Completed", "Inconclusive")
            and job["patches"]
            and job["patches"][0]["state"] == "Rejected"
        ),
        None,
    )
    run["settings"]["retries"] = 0
    if (
        "generatedTests" not in parent
        and parent.get("generated")
        and parent.get("tests")
    ):
        raise ValueError("Repeat the audit to review generated test permissions first.")
    run["generatedTests"] = bool(req.tests and parent.get("generatedTests") is True)
    run["generated"] = parent.get("generated", "")
    run["retained"] = parent.get("retained", [])
    run["savedTests"] = parent.get("savedTests", [])
    run["webCheck"] = parent.get("webCheck", "off")
    run["javaCheck"] = parent.get("javaCheck", False)
    if project_checks(run):
        run["executePython"] = parent.get("executePython", False)
        run["executeTests"] = True
    if parent.get("tests") and not req.tests:
        raise ValueError("Repeat the original isolated tests to review this fix.")
    run.update(
        mode="Fix it now",
        hashes=parent["hashes"],
        fix=dict(
            audit=parent["id"],
            previousAttempt=prior["id"] if prior else None,
            issueKey=issues.key_for(parent, f),
            originalStatus=f["status"],
            issue=issue,
            title=f["title"],
            path=f["path"],
            line=f["line"],
            size=label,
            reason=reason,
            notes=redact(req.notes.strip()),
            reviews=[],
            outcome="",
        ),
    )
    return run


def candidate(source, f, changes):
    if len(changes) != 1 or changes[0]["id"] != f["id"]:
        return None
    change = changes[0]
    old, new = change["original"], change["replacement"]
    if not old or old == new or len(old) + len(new) > 5000 or source.count(old) != 1:
        return None
    first = source[: source.index(old)].count("\n") + 1
    after = source.replace(old, new, 1)
    # Count the actual changed lines, not unchanged text around the edit.
    before_lines = source.splitlines()
    after_lines = after.splitlines()
    index = f["line"] - 1
    if not 0 <= index < len(before_lines):
        return None
    if (
        before_lines[: index + 1] == after_lines[: index + 1]
        or before_lines[index:] == after_lines[-(len(before_lines) - index) :]
    ):
        return None
    if (
        languages.suppresses_checks(f["path"], new)
        or not first <= f["line"] <= first + old.rstrip("\n").count("\n")
        or not after.strip()
        or len(after.encode()) > 200000
        or redact(after) != after
        or any(
            token in after
            for token in ("\0", "\r", "[REDACTED]", "PRIVATE KEY-----", "\ufffd")
        )
    ):
        return None
    return dict(
        id=f["id"],
        path=f["path"],
        before=old,
        after=new,
        beforeHash=digest(source),
        afterHash=digest(after),
        diff=unified(f["path"], source, after),
        rationale=change["rationale"][:1200],
        state="Checking",
        test=None,
    ), after


def excerpt(text, line):
    rows = text.split("\n")
    start = max(line - 31, 0)
    while start < line - 1 and sum(len(s) + 1 for s in rows[start:line]) > 7000:
        start += 1
    snippet = "\n".join(rows[start : start + 90])[:14000]
    return dict(
        firstLine=start + 1,
        lastLine=start + len(snippet.splitlines()),
        totalLines=len(text.splitlines()),
        text=snippet,
    )


def promote(store, r):
    project, _, _ = current(store, r)
    if not store.get("copy", r["id"]):
        raise ValueError("Candidate unavailable.")
    parent = store.get("run", r["fix"]["audit"])
    f = next(i for i in parent["findings"] if i["id"] == r["fix"]["issue"])
    f.update(status="Fixed", fixedBy=r["id"])
    project.update(head=r["id"])
    if "advisories" in project:
        project["advisories"] = [
            i for i in project["advisories"] if i["path"] != f["path"]
        ]
        project["imported"] = len(project["advisories"])
    r["fix"]["outcome"] = "Applied to the CyberShell working copy."
    store.batch(
        ("project", project["id"], project),
        ("run", parent["id"], parent),
        issues.record(store, parent, f, "Fix approved", via=r["id"]),
        ("run", r["id"], r),
        *issues.superseded(store, project, approving=r["id"]),
    )


class FixEngine(Engine):
    def pipeline(self):
        r = self.r
        info = r["fix"]
        project, files, summary = current(self.db, r)
        parent = self.db.get("run", info["audit"])
        f = next(item for item in parent["findings"] if item["id"] == info["issue"])
        path = f["path"]
        source = files[path]
        summary.pop("maskedChecks", None)
        r.update(
            architecture={**summary, "inScope": 1},
            findings=[],
            patches=[],
            coverage={
                p: languages.coverage(p) if p == path else "Indexed" for p in files
            },
        )
        info.update(reviews=[], outcome="")
        self.node("Check source", [])["state"] = "Completed"

        literals = summary.get("literalModules", ())
        baseline, refs, baseline_ok = patch_checks(
            path, files, literals, syntax_repair=f["title"] == "Python syntax error"
        )
        prior = [
            dict(title=i["title"], line=i["line"])
            for i in parent["findings"]
            if i["path"] == path
        ]
        context = dict(
            action="Fix it now",
            audit=parent["id"],
            finding=dict(f, explanation=explanation(f)),
            size=info["size"],
            caution=info["reason"],
            engineer_constraints=info["notes"],
            preexisting=prior[:25],
            before=excerpt(source, f["line"]),
            originalTests=[
                {
                    "state": t["state"],
                    "summary": "Saved test logs withheld."
                    if r.get("retained")
                    else t["summary"][:1200],
                }
                for t in parent.get("tests", [])[:1]
            ],
            reproducer=r["generated"][:6000],
        )
        if info.get("previousAttempt"):
            prev = self.db.get("run", info["previousAttempt"])
            context["previousRejectedAttempt"] = {
                "id": prev["id"],
                "outcome": prev["fix"]["outcome"],
                "reviews": prev["fix"]["reviews"],
                "regressions": [
                    dict(title=x["title"][:200], evidence=x["evidence"][:400])
                    for x in prev["findings"][:8]
                ],
            }
        result = self.invoke(
            "Targeted fix",
            "Remediation",
            ["Check source"],
            dict(context, phase="repair"),
        )
        if not result:
            raise Blocked("Increase the budget to complete the fix.")
        proposed = candidate(source, f, result.get("changes", []))
        if not proposed:
            info["outcome"] = (
                "No safe, anchored edit was returned. Clarify the intended behavior and retry from the original finding."
            )
            return
        patch, after = proposed
        if is_dependency(f):
            issue = pin_error(path, source, after, f["line"], info["notes"])
            if issue:
                info["outcome"] = issue
                return
        r["patches"] = [patch]
        edits = self.db.get("copy", project.get("head"), {})
        edits[path] = dict(base=edits.get(path, {}).get("base", source), text=after)
        self.db.put("copy", r["id"], edits)
        self.event("Candidate applied to an isolated copy")

        def record(item):
            identity = digest(f"{item['path']}:{item['line']}:{item['title']}")[:10]
            if not any(i["id"] == identity for i in r["findings"]):
                origin = item.get("origin", "")
                task = (
                    origin
                    if origin in ("Self-review", "Second opinion")
                    else (
                        "Regression"
                        if origin.startswith("Isolated ")
                        else "Check changes"
                    )
                )
                r.setdefault("findingTasks", {})[identity] = task
                r["findings"].append(
                    dict(
                        item,
                        id=identity,
                        afterFix=dict(
                            audit=info["audit"],
                            issue=f["id"],
                            title=f["title"],
                            run=r["id"],
                        ),
                    )
                )

        checks, _, checks_ok = patch_checks(
            path, {**files, path: after}, literals, refs
        )
        complete = baseline_ok and checks_ok
        if not complete:
            self.limit(
                "Could not verify all affected Python calls. Approval withheld.",
                inconclusive=True,
            )

        def signature(i):
            return i["path"], i["title"], i["evidence"], i.get("ruleContext")

        existing = Counter(map(signature, baseline))
        for item in checks:
            key = signature(item)
            if existing[key] > 0:
                existing[key] -= 1
            else:
                record(item)
        target = next(
            (
                i
                for i in baseline
                if i["path"] == path
                and i["line"] == f["line"]
                and i["title"] == f["title"]
            ),
            None,
        )
        remaining = f["origin"] == "Local checks" and (
            target is None
            or sum(signature(i) == signature(target) for i in checks)
            >= sum(signature(i) == signature(target) for i in baseline)
            or any(
                i["path"] == path
                and i["title"] == f["title"]
                and i["line"] == f["line"]
                for i in checks
            )
        )
        self.node("Check changes", ["Targeted fix"])["state"] = "Completed"
        last = ["Check changes"]
        tests_ok = True
        if r["executeTests"]:
            base = self.test("Baseline", files, last)
            test = self.test("Regression", {**files, path: after}, ["Baseline"])
            patch["test"] = test
            last = ["Regression"]
            prior_test = next(iter(parent.get("tests", [])), None)
            patch["comparison"] = compare_tests(base, test, prior_test)
            tests_ok = patch["comparison"] == "Passed"
            if patch["comparison"] == "Inconclusive":
                self.limit(
                    "Missing, changed or non-reproducible test cases. Approval withheld.",
                    inconclusive=True,
                )
            regressions = [
                v["name"]
                for k, v in test.get("cases", {}).items()
                if v["outcome"] == "failed"
                and base.get("cases", {}).get(k, {}).get("outcome") == "passed"
            ]
            if regressions or (test["state"] == "Failed" and base["state"] == "Passed"):
                record(
                    dict(
                        path=path,
                        line=min(f["line"], len(after.splitlines())),
                        severity="High",
                        title="Regression test failed",
                        role="QA",
                        status="Needs review",
                        origin="Isolated pytest"
                        if not project_checks(r)
                        else "Isolated project checks",
                        evidence="A saved suite or project test regressed."
                        if r.get("retained")
                        else (", ".join(regressions) or test["summary"])[:900],
                        impact="A previously passing case failed on the edited copy.",
                        fix="Compare the failing test with the proposed change.",
                        explanation="A previously passing test failed after the edit.",
                    )
                )
        verified = complete and not remaining and tests_ok
        for secondary in [False, True] if self.cfg.secondary else [False]:
            name = "Second opinion" if secondary else "Self-review"
            review = self.invoke(
                name,
                "Remediation",
                last,
                dict(
                    context,
                    phase="review",
                    after=excerpt(after, f["line"]),
                    diff=patch["diff"],
                    tests=[
                        {
                            k: v
                            for k, v in t.items()
                            if k in ("state", "counts", "name")
                            or (k == "summary" and not r.get("retained"))
                        }
                        for t in r["tests"]
                    ],
                    comparison=patch.get("comparison", "Not run"),
                    checksAfter=checks[:20],
                    checksComplete=complete,
                    reviewer=name,
                ),
                secondary=secondary,
            )
            if not review:
                raise Blocked("Increase the budget to finish reviewing the change.")
            info["reviews"].append(
                dict(
                    name=name,
                    summary=review["summary"][:1000],
                    resolved=review["resolved"],
                )
            )
            verified = verified and review["resolved"] and not review["findings"]
            for item in review["findings"]:
                if (
                    item["path"] == path
                    and 1 <= item["line"] <= len(after.splitlines())
                    and item["evidence"].strip()
                ):
                    record(
                        dict(item, role="Remediation", origin=name, status="Suspected")
                    )
            last = [name]
        if verified and not r["findings"]:
            patch["state"] = "Pending"
            info["outcome"] = (
                (
                    "Local check cleared. "
                    if f["origin"] == "Local checks"
                    else "Model review only. Verify the result manually. "
                )
                + (
                    "Selected checks passed. "
                    if project_checks(r)
                    else "Pytest passed. "
                    if r["tests"]
                    else "Pytest not run. "
                )
                + "Review the diff before applying."
            )
        else:
            patch["state"] = "Rejected"
            info["outcome"] = "Change withheld. " + (
                "Python analysis was incomplete or an imported function disappeared."
                if not complete
                else "The original check still fails."
                if remaining
                else "Check the test results."
                if not tests_ok
                else "Review the new findings and reviewer notes."
            )
        self.node("Report", last)["state"] = "Completed"
