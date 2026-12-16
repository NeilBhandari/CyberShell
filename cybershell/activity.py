"""Local activity ledger. Only fixed event labels, role/provider enums and run IDs."""

import re
import time
from typing import get_args

from .models import ROLES, Provider

LIMIT = 5000
# Keys for HTTP actions are the application's endpoint names, never request paths.
ACTIONS = {
    "ask_chat": "Workspace chat",
    "decision": "Finding decision",
    "clear": "History cleanup",
    "key_update": "Credential update",
    "key_save": "Save credential",
    "key_session": "Session credential",
    "key_forget": "Forget credential",
    "choose_cli": "CLI selection",
    "test_model": "Model connection test",
    "save": "Settings update",
    "add": "Local import",
    "add_github": "GitHub import",
    "import_report": "Report import",
    "restore": "Restore working copy",
    "write_local": "Write local files",
    "rollback_local": "Roll back local files",
    "archive": "Repository export",
    "publish": "Publish branch",
    "fix": "Fix request",
    "start": "Audit request",
    "resume": "Resume request",
    "cancel": "Cancel request",
    "decide": "Patch decision",
    "approve_patch": "Approve patch",
    "reject_patch": "Reject patch",
    "export": "Report export",
    "save_test": "Save test",
    "remove_suite": "Remove saved test",
    "evidence_export": "Evidence export",
    "compare_pr": "Pull request review",
    "pr_evidence": "Pull request export",
    "publish_pr": "Post pull request review",
    "agent": "Agent call",
    "secondary": "Second opinion",
    "filtered": "Filtered model input",
    "generated": "Generated test execution",
    "python": "Docker · pytest",
    "java": "Docker · Java",
    "web": "Docker · JS / TS",
    "run": "Audit",
    "repair": "Fix it now",
}
OUTCOMES = {
    "Allowed",
    "Denied",
    "Started",
    "Completed",
    "Paused",
    "Failed",
    "Passed",
    "Cancelled",
    "Partial",
    "Inconclusive",
    "Unavailable",
    "Withheld",
}


class Activity:
    def __init__(self, store):
        self.store = store
        with store.lock, store.db:
            store.db.execute(
                """CREATE TABLE IF NOT EXISTS activity (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL,
                  action TEXT NOT NULL, outcome TEXT NOT NULL, run TEXT NOT NULL,
                  role TEXT NOT NULL, provider TEXT NOT NULL
                )"""
            )

    def record(self, action, outcome, *, run="", role="", provider=""):
        if action not in ACTIONS or outcome not in OUTCOMES:
            raise ValueError("Unknown activity.")
        row = (
            time.time(),
            action,
            outcome,
            run if re.fullmatch("[a-f0-9]{12}", run) else "",
            role if role in ROLES else "",
            provider if provider in get_args(Provider) else "",
        )
        with self.store.lock, self.store.db as db:
            seq = db.execute(
                "INSERT INTO activity(at,action,outcome,run,role,provider) VALUES (?,?,?,?,?,?)",
                row,
            ).lastrowid
            if seq > LIMIT:
                db.execute("DELETE FROM activity WHERE seq <= ?", (seq - LIMIT,))

    def recent(self, before=0, limit=25):
        with self.store.lock:
            rows = self.store.db.execute(
                """SELECT seq,at,action,outcome,run,role,provider FROM activity
                   WHERE (?=0 OR seq<?) ORDER BY seq DESC LIMIT ?""",
                (before, before, limit + 1),
            ).fetchall()
        return dict(
            entries=[
                dict(
                    seq=n,
                    at=at,
                    action=ACTIONS[key],
                    outcome=state,
                    run=run,
                    role=role,
                    provider=provider,
                )
                for n, at, key, state, run, role, provider in rows[:limit]
            ],
            more=len(rows) > limit,
            capacity=LIMIT,
        )
