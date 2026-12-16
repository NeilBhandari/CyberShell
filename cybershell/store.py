"""Single-process store. Atomic document checkpoints, plus per-file cache."""

import json
import sqlite3
import threading

from .activity import Activity
from .models import Settings


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS docs (kind TEXT,id TEXT,data TEXT, PRIMARY KEY(kind,id))"
        )
        self.activity = Activity(self)
        for run in self.all("run"):
            if run["state"] in ("Running", "Queued"):
                run.update(
                    state="Paused", error="Server restarted. Resume to continue."
                )
                for task in run.get("tasks", []):
                    if task["state"] in ("Running", "Waiting"):
                        task["state"] = "Paused"
                self.put("run", run["id"], run)
                self.activity.record(
                    "repair" if run.get("fix") else "run", "Paused", run=run["id"]
                )

    def put(self, kind, key, value):
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO docs VALUES (?,?,?)",
                (kind, key, json.dumps(value)),
            )

    def batch(self, *documents):
        with self.lock, self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO docs VALUES (?,?,?)",
                [(kind, key, json.dumps(value)) for kind, key, value in documents],
            )

    def get(self, kind, key, default=None):
        with self.lock:
            row = self.db.execute(
                "SELECT data FROM docs WHERE kind=? AND id=?", (kind, key)
            ).fetchone()
            return json.loads(row[0]) if row else default

    def all(self, kind):
        with self.lock:
            return [
                json.loads(r[0])
                for r in self.db.execute(
                    "SELECT data FROM docs WHERE kind=? ORDER BY rowid DESC", (kind,)
                )
            ]

    def discard_failed_apply(self, project, key):
        """Restore the prior project and remove only this aborted attempt's backup."""
        with self.lock, self.db:
            self.db.execute(
                "DELETE FROM docs WHERE kind='local_backup' AND id=?", (key,)
            )
            self.db.execute(
                "INSERT OR REPLACE INTO docs VALUES ('project',?,?)",
                (project["id"], json.dumps(project)),
            )

    def settings(self):
        return Settings.model_validate(self.get("config", "active", {}))

    def previous(self, project, run_id):
        return next(
            (
                r
                for r in sorted(self.all("run"), key=lambda r: -r["started"])
                if r["project"] == project
                and r["id"] != run_id
                and r["state"] in ("Completed", "Partial", "Inconclusive")
                and not r["benchmark"]
                and not r.get("fix")
            ),
            None,
        )
