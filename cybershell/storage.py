"""Preview and remove local records without opening any repository or contacting a service."""

import hashlib
import json
import time
from collections import Counter
from typing import Literal

from pydantic import AliasChoices, Field

from .issues import FINISHED
from .models import Strict


class Selection(Strict):
    action: Literal["cache", "prune", "forget"]
    project: str = ""
    days: int = Field(default=90, ge=1, le=3650)


class Confirmation(Selection):
    token: str = Field(validation_alias=AliasChoices("previewId", "token"))
    confirm: str
    loseChanges: bool = False


def summary(store):
    with store.lock:
        totals = [
            dict(kind=k, count=n, bytes=size)
            for k, n, size in store.db.execute(
                "SELECT kind,COUNT(*),SUM(length(CAST(data AS BLOB))) FROM docs GROUP BY kind ORDER BY kind"
            )
        ]
        page_size = store.db.execute("PRAGMA page_size").fetchone()[0]
        size = store.db.execute("PRAGMA page_count").fetchone()[0] * page_size
        unused = store.db.execute("PRAGMA freelist_count").fetchone()[0] * page_size
        return dict(totals=totals, bytes=size, reusable=unused)


def protected(runs, project, cutoff, store):
    keep = set()
    latest = max(
        (
            r
            for r in runs.values()
            if not r["benchmark"] and not r.get("fix") and r["state"] in FINISHED
        ),
        key=lambda r: r["started"],
        default=None,
    )
    if latest:
        keep.add(latest["id"])
    for key, r in runs.items():
        if (
            r["started"] >= cutoff
            or r["state"] in ("Queued", "Running", "Paused")
            or any(p["state"] == "Pending" for p in r["patches"])
        ):
            keep.add(key)
    if project.get("head"):
        keep.add(project["head"])
    backup = project.get("backup")
    visited = set()
    while backup:
        if backup in visited:
            raise ValueError("Invalid backup chain. No records were changed.")
        visited.add(backup)
        keep.add(backup)
        data = store.get("local_backup", backup)
        if not data:
            raise ValueError("A local backup is missing. No records were changed.")
        backup = data.get("previous")
    queue = list(keep)
    while queue:
        key = queue.pop()
        r = runs.get(key)
        if not r:
            continue
        refs = [r.get("head"), (r.get("fix") or {}).get("audit")]
        if r["state"] in ("Queued", "Running", "Paused"):
            refs.extend(
                [r.get("baselineId"), (r.get("fix") or {}).get("previousAttempt")]
            )
        for f in r["findings"]:
            refs.extend([f.get("fixedBy"), f.get("carriedFrom")])
        for ref in refs:
            if ref in runs and ref not in keep:
                keep.add(ref)
                queue.append(ref)
    return keep


def plan(store, req):
    keys = set()
    warning = False
    label = "CLEAR CACHE"
    kept = 0
    if req.action == "cache":
        if req.project:
            raise ValueError("The analysis cache is shared across projects.")
    else:
        project = store.get("project", req.project)
        if not project:
            raise ValueError("Choose a repository.")
        if project.get("pendingLocal"):
            raise ValueError(
                "Recover the interrupted local write before managing history."
            )
        runs = {r["id"]: r for r in store.all("run") if r["project"] == req.project}
        if req.action == "forget":
            if project.get("sample"):
                raise ValueError("The bundled sample can only be pruned.")
            if any(
                r["state"] in ("Paused", "Queued", "Running") for r in runs.values()
            ):
                raise ValueError(
                    "Finish or cancel paused audits before removing this project."
                )
            label = project["name"]
            warning = bool(
                project.get("head")
                or project.get("backup")
                or any(
                    p["state"] == "Pending" for r in runs.values() for p in r["patches"]
                )
            )
            keys.add(("project", req.project))
            if store.get("suites", req.project) is not None:
                keys.add(("suites", req.project))
            keys.update(
                ("issue", r["id"])
                for r in store.all("issue")
                if r["project"] == req.project
            )
            keep = set()
        else:
            label = "PRUNE"
            keep = protected(runs, project, time.time() - 86400 * req.days, store)
            kept = len(keep.intersection(runs))
        for key in runs.keys() - keep:
            keys.update((kind, key) for kind in ("run", "copy", "local_backup"))
        if project.get("github"):
            retained = {runs[k].get("revision") for k in keep if k in runs}
            if req.action == "prune":
                retained.add(project["revision"])
            for (ref,) in store.db.execute("SELECT id FROM docs WHERE kind='archive'"):
                prefix = req.project + "."
                if ref.startswith(prefix) and ref[len(prefix) :] not in retained:
                    keys.add(("archive", ref))
    # Cache entries are content-addressed and can be shared by projects.
    if req.action in ("cache", "forget"):
        keys.update(
            ("cache", k)
            for (k,) in store.db.execute("SELECT id FROM docs WHERE kind='cache'")
        )
    counts = Counter()
    total = 0
    rows = []
    stamp = hashlib.sha256(
        json.dumps(
            [req.action, req.project, req.days, label, warning], ensure_ascii=True
        ).encode()
    )
    for kind, key in sorted(keys):
        row = store.db.execute(
            "SELECT data FROM docs WHERE kind=? AND id=?", (kind, key)
        ).fetchone()
        if not row:
            continue
        data = row[0].encode()
        total += len(data)
        stamp.update(json.dumps([kind, key, hashlib.sha256(data).hexdigest()]).encode())
        counts[kind] += 1
        rows.append((kind, key))
    return dict(
        counts=dict(counts),
        bytes=total,
        token=stamp.hexdigest(),
        label=label,
        loseChanges=warning,
        kept=kept,
    ), rows


def manage(store, request):
    with store.lock, store.db:
        preview, rows = plan(store, request)
        if isinstance(request, Confirmation):
            if (
                preview["token"] != request.token
                or request.confirm != preview["label"]
                or not rows
            ):
                raise ValueError(
                    "The selection or its contents changed. Preview the cleanup again."
                )
            if preview["loseChanges"] and not request.loseChanges:
                raise ValueError(
                    "Confirm loss of working copies, pending changes and local rollback history."
                )
            store.db.executemany("DELETE FROM docs WHERE kind=? AND id=?", rows)
        return preview
