"""Local, single-user FastAPI boundary."""

import asyncio
import json
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from .engine import Engine, create, identifier
from .models import ROOT, SAMPLE, Audit, Settings, Strict
from .runtime import registry, status
from .snapshot import TYPES, repository, snapshot
from .store import Store
from .tools import trivy


class Import(Strict):
    path: str = Field(min_length=1, max_length=1000)
    authorized: Literal[True]


class Decision(Strict):
    state: Literal["Approved", "Rejected"]


class Resume(Strict):
    extra: int = Field(default=0, ge=0, le=10)


def public(run):
    return {
        k: v for k, v in run.items() if k not in ("results", "hashes", "advisories")
    }


def report(r):
    lines = [
        "# CyberShell audit · " + r["name"],
        f"{r['mode']} · {r['state']} · {r['duration']}s · {r['calls']} Codex attempts",
        "",
        "## Scope",
        " · ".join(
            [
                f"{r['architecture'].get('inScope', 0)} files in scope",
                f"{r['architecture'].get('skipped', 0)} skipped",
                *r["architecture"].get("languages", {}).keys(),
            ]
        ),
        r["strategy"],
        r["error"],
        "",
        "## Findings",
    ]
    for f in r["findings"]:
        lines.extend(
            [
                f"### {f['severity']} · {f['title']} ({f['status']})",
                f"{f['path']}:{f['line']} · {f['origin']} · {f['role']}",
                f["evidence"],
                f["impact"],
                "Recommendation — " + f["fix"],
                f.get("review", ""),
                "",
            ]
        )
    lines.append("## Test evidence")
    lines.extend(
        [f"{v['name']} · {v['state']}\n\n{v['summary']}" for v in r["tests"]]
        or ["No isolated tests executed."]
    )
    lines.append("## Proposed changes")
    for p in r["patches"]:
        lines.extend(
            [
                p["state"] + " · " + p["path"],
                p["rationale"],
                ("~~~diff\n" + p["diff"] + "\n~~~")
                if p["state"] == "Approved"
                else "Diff withheld pending approval or rejected.",
            ]
        )
    lines.append("## Workflow")
    lines.extend(f"- {t['name']} · {t['state']} {t['model']}" for t in r["tasks"])
    lines.extend(
        [
            "## Usage reported by Codex",
            "| Agent | Model | Input | Output | Cached |\n| --- | --- | ---: | ---: | ---: |\n"
            + "\n".join(
                f"| {e['name']} | {e['model']} | {e.get('input_tokens', '—')} | {e.get('output_tokens', '—')} | {e.get('cached_input_tokens', '—')} |"
                for e in r["usage"]
            )
            if r["usage"]
            else "No usage measurements.",
            "",
            "Verified means a deterministic check matched. Imported advisories, model opinions and test output need human review. No changes were applied.",
        ]
    )
    return "\n\n".join(line.strip() for line in lines if line.strip()) + "\n"


def application(path=None):
    lock = threading.RLock()
    active = {}

    @asynccontextmanager
    async def lifespan(app):
        location = path or os.environ.get(
            "CYBERSHELL_DB", str(ROOT / ".cybershell" / "state.sqlite")
        )
        Path(location).parent.mkdir(parents=True, exist_ok=True)
        db = Store(location)
        app.state.db = db
        if not db.get("project", "sample"):
            db.put(
                "project",
                "sample",
                dict(id="sample", name="orbit-api", path=str(SAMPLE), sample=True),
            )
            Engine(db, create(db, Audit(project="sample", mode="Quick"))).execute()
        yield
        for stop in list(active.values()):
            stop.set()
        if not active:
            db.db.close()

    app = FastAPI(
        title="CyberShell",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    def db():
        return app.state.db

    @app.middleware("http")
    async def local(request: Request, call_next):
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if host.split(":")[0] not in {"localhost", "127.0.0.1"} or (
            origin and origin != "http://" + host
        ):
            return JSONResponse({"detail": "Loopback access only"}, 403)
        if request.url.path.startswith("/api/") and request.method != "GET":
            if request.headers.get("x-cybershell") != "local":
                return JSONResponse({"detail": "Expected local app request"}, 403)
            if (
                not request.headers.get("content-length", "").isdigit()
                or int(request.headers["content-length"]) > 2_000_000
            ):
                return JSONResponse({"detail": "Request too large"}, 413)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def lookup(kind, key):
        doc = db().get(kind, key)
        if not doc:
            raise HTTPException(404, "Unknown " + kind)
        return doc

    def launch(r):
        if active:
            raise HTTPException(409, "An audit is already in progress.")
        stop = threading.Event()
        active[r["id"]] = stop
        r["state"] = "Queued"
        db().put("run", r["id"], r)

        def worker():
            try:
                Engine(db(), r, stop).execute()
            finally:
                with lock:
                    active.pop(r["id"], None)

        threading.Thread(target=worker, daemon=True).start()
        return {"id": r["id"]}

    @app.get("/api/state")
    def state():
        projects = [
            {k: v for k, v in p.items() if k != "advisories"}
            for p in db().all("project")
        ]
        return dict(
            projects=projects,
            runs=sorted(
                [public(r) for r in db().all("run")], key=lambda r: -r["started"]
            ),
            settings=db().settings(),
            skills=registry(),
        )

    @app.get("/api/runtime")
    def runtime():
        return status()

    @app.post("/api/settings")
    def save(value: Settings):
        db().put("config", "active", value.model_dump())
        return value

    @app.post("/api/projects")
    def add(req: Import):
        try:
            raw = req.path.strip()
            if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
                raw = raw[1:-1]
            path = repository(raw)
            snapshot(path)
        except (OSError, ValueError) as exc:
            raise HTTPException(
                400,
                str(exc) if isinstance(exc, ValueError) else "Directory unavailable.",
            ) from exc
        with lock:
            for p in db().all("project"):
                if Path(p["path"]) == path:
                    return {"id": p["id"]}
            key = identifier()
            db().put(
                "project",
                key,
                dict(id=key, name=path.name, path=str(path), sample=False),
            )
        return {"id": key}

    @app.get("/api/projects/{key}/source")
    def source(key: str, file: str | None = None, audit: str | None = None):
        """Serve only entries already admitted and masked by the audit snapshot."""
        project = lookup("project", key)
        previous = lookup("run", audit) if audit else None
        if previous and previous["project"] != key:
            raise HTTPException(404, "Audit does not belong to this repository.")
        try:
            files, hashes, _ = snapshot(repository(project["path"]))
        except (OSError, ValueError) as exc:
            raise HTTPException(
                409,
                "Cannot read the source folder. Check the local path and file limits.",
            ) from exc
        paths = sorted(files, key=str.casefold)
        selected = paths[0] if file is None else file
        if selected not in files:
            raise HTTPException(
                404, "This file is missing or excluded from the current snapshot."
            )
        return {
            "paths": paths,
            "path": selected,
            "language": TYPES.get(Path(selected).suffix.lower(), "Text"),
            "text": files[selected],
            "changed": bool(
                previous and previous["hashes"].get(selected) != hashes[selected]
            ),
        }

    @app.post("/api/projects/{key}/trivy")
    def import_report(key: str, data: dict):
        project = lookup("project", key)
        try:
            items = trivy(data, snapshot(repository(project["path"]))[0])
        except (TypeError, KeyError, ValueError, OSError, AttributeError) as exc:
            raise HTTPException(400, "Cannot read this Trivy report.") from exc
        if not items:
            raise HTTPException(
                400, "No supported advisories matched relative file paths."
            )
        project.update(advisories=items, imported=len(items))
        db().put("project", key, project)
        return {"count": len(items)}

    @app.post("/api/audits")
    def start(req: Audit):
        with lock:
            if active:
                raise HTTPException(409, "Wait for the active audit or cancel it.")
            try:
                return launch(create(db(), req))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

    @app.post("/api/audits/{key}/resume")
    def resume(key: str, req: Resume):
        with lock:
            r = lookup("run", key)
            if r["state"] != "Paused" or active:
                raise HTTPException(409, "Only paused audits can resume when idle.")
            if req.extra and (
                r["benchmark"] or r["settings"]["calls"] + req.extra > 24
            ):
                raise HTTPException(400, "Budget extension unavailable.")
            r["settings"]["calls"] += req.extra
            if req.extra:
                r["events"].append(
                    dict(
                        at=time.time(),
                        message=f"User authorized {req.extra} additional calls",
                    )
                )
            return launch(r)

    @app.post("/api/audits/{key}/cancel")
    def cancel(key: str):
        with lock:
            if key in active:
                active[key].set()
            else:
                r = lookup("run", key)
                if r["state"] != "Paused":
                    raise HTTPException(409, "This run has finished.")
                r["state"] = "Cancelled"
                r["events"].append(dict(at=time.time(), message="Cancelled"))
                db().put("run", key, r)
        return {"id": key}

    @app.post("/api/audits/{key}/patch/{issue}")
    def decide(key: str, issue: str, decision: Decision):
        with lock:
            r = lookup("run", key)
            patch = next((p for p in r["patches"] if p["id"] == issue), None)
            if not patch or patch["state"] != "Pending" or r["state"] != "Completed":
                raise HTTPException(409, "No pending proposal on a completed run.")
            patch["state"] = decision.state
            r["events"].append(
                dict(at=time.time(), message=f"{issue} · {decision.state} by user")
            )
            db().put("run", key, r)
            return {"state": decision.state}

    @app.get("/api/audits/{key}/events")
    async def stream(key: str):
        lookup("run", key)

        async def changes():
            last = None
            while True:
                r = public(lookup("run", key))
                if r != last:
                    yield "data: " + json.dumps(r) + "\n\n"
                    last = r
                if r["state"] not in ("Running", "Queued"):
                    break
                await asyncio.sleep(0.4)

        return StreamingResponse(changes(), media_type="text/event-stream")

    @app.get("/api/audits/{key}/report")
    def export(key: str):
        return PlainTextResponse(
            report(lookup("run", key)),
            headers={"Content-Disposition": "attachment; filename=cybershell-audit.md"},
        )

    @app.get("/api/comparison")
    def comparison():
        return json.loads(
            (ROOT / "docs" / "comparison.json").read_text(encoding="utf8")
        )

    if (ROOT / "web/dist").is_dir():
        app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True))
    return app


app = application()
