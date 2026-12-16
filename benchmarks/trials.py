"""Cold, isolated trials with no user projects, overrides or prior findings."""

from datetime import datetime, timezone

from cybershell.engine import Engine, create
from cybershell.evaluation import FIXTURES, MODES, fixture
from cybershell.models import Audit, Connection
from cybershell.store import Store


def trial(key, mode, consent, *, paired=False):
    db = Store(":memory:")
    try:
        db.put("project", key, fixture(key))
        req = Audit(project=key, mode=mode, benchmark=True, consent=consent)
        initial = create(db, req)
        if paired:
            if mode != "Standard" or not consent:
                raise ValueError(
                    "Paired trials require a confirmed Standard benchmark."
                )
            initial["settings"]["secondary"] = Connection().model_dump()
        run = Engine(db, initial).execute()
        fields = (
            "project",
            "name",
            "mode",
            "state",
            "error",
            "limitations",
            "duration",
            "started",
            "calls",
            "usage",
            "metrics",
            "hashes",
            "checkVersion",
            "tools",
        )
        # Keep a compact evidence trail, excluding excerpts, prompts and raw responses.
        row = {field: run.get(field) for field in fields}
        row["findings"] = [
            {k: f[k] for k in ("title", "path", "line", "origin", "status")}
            for f in run["findings"]
        ]
        if paired:
            row["reviewTrace"] = run.get("reviewTrace", [])
            row["taskSeconds"] = {
                t["name"]: t["seconds"] for t in run["tasks"] if t.get("seconds")
            }
        row["budget"] = 0 if mode == "Quick" else run["settings"]["calls"]
        row["model"] = run["settings"]["model"] if mode != "Quick" else None
        row["effort"] = run["settings"]["effort"] if mode != "Quick" else None
        return row
    finally:
        db.db.close()


def measure(with_codex, only, save):
    rows = []
    cohort = {
        "started": datetime.now(timezone.utc).isoformat(),
        "trials": rows,
        "projects": [key for key, slug in FIXTURES.items() if not only or only == slug],
    }
    for key, slug in FIXTURES.items():
        if only and only != slug:
            continue
        for mode in MODES if with_codex else ("Quick",):
            row = trial(key, mode, with_codex)
            rows.append(row)
            print(
                slug,
                mode,
                row["state"],
                row["error"],
                "hits",
                row["metrics"].get("hits", "-"),
                "calls",
                row["calls"],
                flush=True,
            )
            save(cohort)
            if row["state"] in ("Paused", "Cancelled"):
                return cohort
    return cohort
