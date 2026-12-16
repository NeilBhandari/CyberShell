"""Repository-scoped finding identities and human decisions, separate from model evidence."""

import ast
import json
import time
from collections import Counter
from datetime import datetime, timezone
from typing import Literal

from pydantic import Field

from .models import Strict
from .rules import EXPLANATIONS
from .snapshot import digest, redact

FINISHED = ("Completed", "Partial", "Inconclusive")


class ReviewDecision(Strict):
    action: Literal["Assign", "Acknowledge", "Dismiss", "Accept risk", "Reopen"]
    reason: str = Field(default="", max_length=600)
    assignee: str = Field(default="", max_length=80)
    days: int | None = Field(default=None, ge=1, le=365)
    version: int = Field(ge=0)


def fallback(run, item):
    # Historical runs did not save line anchors. Keep their decisions scoped to that revision.
    return digest(
        json.dumps(
            [
                run.get("project"),
                item.get("id"),
                run.get("hashes", {}).get(item.get("path")),
            ]
        )
    )[:20]


def identify(run, files, *, comparison=False):
    """Ignore line shifts. For ambiguous matches, prefer a new decision to a false dismissal."""
    groups = []
    symbols = {}
    for path in {f["path"] for f in run["findings"] if f["path"].endswith(".py")}:
        try:
            tree = ast.parse(files.get(path, ""))
            symbols[path] = sorted(
                (n.lineno, n.end_lineno or n.lineno, n.name)
                for n in ast.walk(tree)
                if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            )
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            pass
    for item in run["findings"]:
        if item.get("issueKey"):
            continue
        path = item["path"]
        rows = files.get(path, "").splitlines()
        line = item["line"]
        code = rows[line - 1].strip() if 0 < line <= len(rows) else ""
        masked = not code or "[REDACTED]" in code or item.get("unlocated")
        anchor = run["hashes"].get(path) if masked else code
        if item.get("origin") == "Local checks" and item["title"] in EXPLANATIONS:
            anchor = (
                (None if comparison else code, item["ruleContext"])
                if item.get("ruleContext") and not masked
                else run["hashes"].get(path)
            )
        if path.endswith(".py"):
            anchor = (
                (code, [n for first, last, n in symbols[path] if first <= line <= last])
                if path in symbols and not masked
                else run["hashes"].get(path)
            )
        if comparison and item["title"] == "Sensitive-looking assignment redacted":
            anchor = (
                run["architecture"]
                .get("maskMatches", {})
                .get(path, {})
                .get(line, anchor)
            )
        key = digest(
            json.dumps(
                [
                    run["project"],
                    path,
                    item["role"],
                    item["title"].strip().casefold(),
                    anchor,
                ]
            )
        )
        groups.append((item, key))
    counts = Counter(key for _, key in groups)
    for item, key in groups:
        if counts[key] > 1:
            key = digest(key + str(item["line"]) + run["hashes"].get(item["path"], ""))
        item["issueKey"] = key[:20]


def status(doc, now=None):
    current = doc.get("state", "Open")
    expires = doc.get("expires")
    expired = bool(expires and expires <= (time.time() if now is None else now))
    return dict(
        state="Open" if expired else current,
        expired=expired,
        expires=expires,
        assignee=doc.get("assignee", ""),
        reason=doc.get("reason", ""),
        version=len(doc.get("history", [])),
    )


def key_for(run, item):
    key = item.get("issueKey") or fallback(run, item)
    # Benchmark reports must never inherit an assignee, reason or dismissal.
    if run.get("benchmark") and not key.startswith("benchmark-"):
        return "benchmark-" + key
    return key


def present(run, item, records):
    key = key_for(run, item)
    triage = status(records.get(key, {}))
    if item.get("status") in ("Fixed", "Rejected"):
        triage.update(state=item["status"], expires=None, expired=False, reason="")
    return dict(item, issueKey=key, triage=triage)


def record(
    store,
    run,
    item,
    action,
    reason="",
    *,
    days=None,
    owner=None,
    version=None,
    via=None,
):
    key = key_for(run, item)
    doc = store.get("issue", key, dict(id=key, project=run["project"], history=[]))
    if doc["project"] != run["project"] or (
        version is not None and version != len(doc["history"])
    ):
        raise ValueError("This decision changed. Refresh before retrying.")
    if redact(reason) != reason or (owner and redact(owner) != owner):
        raise ValueError("Remove sensitive text from decision notes.")
    now = time.time()
    if action == "Assign":
        doc["assignee"] = owner
    elif action in ("Dismiss", "Accept risk", "Acknowledge", "Reopen"):
        if not reason:
            raise ValueError("Enter a reason for this decision.")
        if action in ("Dismiss", "Accept risk") and days is None:
            raise ValueError("Choose an expiry between 1 and 365 days.")
        doc.update(
            state={
                "Dismiss": "Dismissed",
                "Accept risk": "Risk accepted",
                "Acknowledge": "Acknowledged",
                "Reopen": "Open",
            }[action],
            reason=reason,
            expires=now + days * 86400
            if action in ("Dismiss", "Accept risk")
            else None,
        )
    elif action in ("Fix approved", "Restored"):
        doc.update(state="Open", reason="", expires=None)
    doc["history"].append(
        dict(
            at=now,
            action=action,
            reason=reason,
            assignee=doc.get("assignee", ""),
            expires=doc.get("expires"),
            audit=run["id"],
            finding=item["id"],
            via=via,
        )
    )
    return "issue", key, doc


def superseded(store, project, *, approving=None, hashes=None):
    """Retire completed fix proposals that no longer target the active copy."""
    for job in store.all("run"):
        if (
            job["project"] != project["id"]
            or job["id"] == approving
            or not job.get("fix")
            or job["state"] != "Completed"
            or (
                job.get("head") == project.get("head")
                and job.get("revision") == project.get("revision")
                and job.get("localVersion") == project.get("localVersion")
                and (hashes is None or job.get("hashes") == hashes)
            )
        ):
            continue
        pending = [p for p in job["patches"] if p["state"] == "Pending"]
        if pending:
            for p in pending:
                p["state"] = "Superseded"
            job["fix"]["outcome"] = (
                "The working copy changed. Run a fresh audit to review this issue."
            )
            yield "run", job["id"], job


def describe(item):
    t = item.get("triage")
    if not t:
        return ""
    parts = ["Issue " + item["issueKey"], t["state"]]
    if t["assignee"]:
        parts.append("Assigned to " + t["assignee"])
    if t["expires"]:
        parts.append(
            ("Expired " if t["expired"] else "Expires ")
            + datetime.fromtimestamp(t["expires"], timezone.utc).strftime(
                "%Y-%m-%d %H:%M UTC"
            )
        )
    if t["reason"]:
        parts.append(t["reason"])
    return " · ".join(parts)
