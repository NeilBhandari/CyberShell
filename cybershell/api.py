"""Local, single-user FastAPI boundary."""

import asyncio
import hashlib
import io
import json
import os
import threading
import time
import zipfile
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from . import (
    __version__,
    activity,
    chat,
    cloud,
    compare,
    delivery,
    evaluation,
    evidence,
    github,
    graph,
    installations,
    issues,
    languages,
    local_changes,
    policy,
    retained,
    storage,
    vault,
)
from .engine import Engine, create, identifier, resume_extra
from .explanations import explanation
from .fixes import (
    FixEngine,
    FixRequest,
    is_dependency,
    promote,
    size,
    start_fix,
)
from .languages import language
from .models import (
    ROOT,
    Approval,
    Audit,
    Cloud,
    Connection,
    Provider,
    Settings,
    Strict,
    Threshold,
)
from .runtime import (
    Blocked,
    Codex,
    model_options,
    registry,
    selected_cli,
    status,
    validate,
)
from .scope import checkout_prefix
from .snapshot import digest, project_source, redact, repository, scope_id, snapshot
from .store import Store
from .tools import trivy
from .workspace import exclusive_workspace


class ApplyLocal(Strict):
    head: str = Field(min_length=1, max_length=64)
    review: str = Field(pattern="^[a-f0-9]{64}$")
    confirm: Approval


class UndoLocal(Strict):
    backup: str = Field(min_length=1, max_length=64)
    confirm: Approval


class CliChoice(Strict):
    tool: Literal["codex", "claude"]
    pin: str = Field(pattern="^([0-9a-f]{64})?$")


class ModelTest(Connection):
    manual: bool = False


class Import(Strict):
    includeUntracked: bool = False
    path: str = Field(min_length=1, max_length=1000)
    authorized: Approval


class PRReview(Strict):
    blockAt: Threshold | None = None
    url: str = Field(max_length=250)
    authorized: Approval


class PostReview(Strict):
    confirm: str = Field(max_length=160)
    approved: Approval


class GitHubImport(Strict):
    authenticated: bool = False
    url: str = Field(min_length=1, max_length=256)
    authorized: Approval


class Decision(Strict):
    state: Literal["Approved", "Rejected"]


class Resume(Strict):
    extra: int = Field(default=0, ge=0, le=10)
    connectionConsent: str | None = None


class SettingsWrite(Settings):
    configVersion: str = Field(exclude=True)


def version(settings):
    return digest(json.dumps(settings.model_dump(), sort_keys=True))


def public(run, records=None):
    result = {
        k: v
        for k, v in run.items()
        if k not in ("results", "hashes", "diskHashes", "advisories")
    }
    result["scopeDigest"] = scope_id(run.get("hashes", {}))
    if run.get("state") == "Paused":
        result["resumeExtra"] = resume_extra(run)
    if run.get("retained"):
        result["retained"] = [
            {k: v for k, v in s.items() if k != "source"} for s in run["retained"]
        ]
    result["findings"] = [
        dict(
            issues.present(run, f, records or {}),
            dependency=is_dependency(f),
            explanation=explanation(f),
            fixSize=size(f)[0],
            caution=size(f)[1],
        )
        for f in run["findings"]
    ]
    return result


def workspace_runs(runs, records, focus="", history=-1):
    """Return light history rows and load full evidence on demand."""
    projects = set()
    for index, run in enumerate(runs):
        recent = (
            run["state"] in issues.FINISHED
            and not run.get("fix")
            and not run["benchmark"]
            and run["project"] not in projects
        )
        if recent:
            projects.add(run["project"])
        if run["id"] == focus or run["state"] in ("Running", "Queued"):
            yield public(run, records)
            continue
        include = recent or index // 15 == history
        row = {
            k: run[k]
            for k in (
                "id",
                "name",
                "project",
                "mode",
                "head",
                "localVersion",
                "reviewStats",
                "started",
                "state",
                "calls",
                "duration",
                "benchmark",
                "revision",
                "incremental",
                "javaCheck",
                "webCheck",
                "executePython",
                "generatedTests",
                "metrics",
                "usage",
            )
            if k in run
        }
        row.update(
            brief=True,
            scopeDigest=scope_id(run.get("hashes", {}))
            if include or run.get("fix")
            else None,
            events=run["events"][-12:] if index < 12 else [],
            settings={k: run["settings"].get(k) for k in ("calls", "provider")},
            patches=[dict(state=p["state"]) for p in run["patches"]],
            tests=[dict(state=t["state"]) for t in run["tests"]],
            tasks=[],
            architecture={},
            generated="",
            error="",
            strategy="",
        )
        if run.get("fix"):
            row["fix"] = {
                k: run["fix"].get(k) for k in ("audit", "issue", "title", "issueKey")
            }
        if include:
            row["findings"] = public(run, records)["findings"]
        else:
            row["findings"] = []
            row["openCount"] = sum(
                1
                for f in run["findings"]
                if f["status"] not in ("Fixed", "Rejected")
                and issues.status(records.get(issues.key_for(run, f), {}))["state"]
                not in ("Dismissed", "Risk accepted")
            )
        yield row


def report(r):
    lines = [
        "# CyberShell audit · " + r["name"],
        f"{r['mode']} · {r['state']} · {r['duration']}s · {r['calls']} model attempts",
        "",
        "Runtime · " + r["settings"].get("provider", "chatgpt")
        if r["calls"]
        else "Local checks",
        "## Scope",
        ("GitHub commit " + r["revision"]) if r.get("revision") else "",
        " · ".join(
            [
                f"{r['architecture'].get('inScope', 0)} files in scope",
                f"{r['architecture'].get('skipped', 0)} skipped",
                *r["architecture"].get("languages", {}).keys(),
            ]
        ),
        f"{r['architecture'].get('files', 0)} indexed · {len({p for t in r['tasks'] if t['state'] == 'Completed' for p in t.get('ranges', {})})} files with model excerpts"
        if r.get("coverage")
        else "",
        " · ".join(f"{value} {key}" for key, value in r.get("delta", {}).items()),
        *r.get("limitations", []),
        r["strategy"],
        r["error"],
        "",
        "## Findings",
    ]
    if r.get("benchmark") and (m := r.get("metrics")):
        lines[-1:] = [
            "## Benchmark",
            f"{m['hits']} of {m['targets']} labeled lines matched · {m['false']} off label.",
            *(
                [f"Input fingerprint `{m['fingerprint']}`"]
                if m.get("fingerprint")
                else []
            ),
            *[f"- Matched · `{p}:{n}`" for p, n in m.get("matched", [])],
            *[f"- Off label · `{p}:{n}`" for p, n in m.get("offLabel", [])],
            "",
            "## Findings",
        ]
    if r.get("fix"):
        info = r["fix"]
        lines.extend(
            [
                f"Fix it now · {info['title']} #{info['issue']} · audit {info['audit']} · {info['size']}",
                info["outcome"],
            ]
        )
        lines.extend(v["name"] + " — " + v["summary"] for v in info["reviews"])
    for f in r["findings"]:
        lines.extend(
            [
                f"### {f['severity']} · {f['title']} ({f['status']})",
                f"{f['path']}:{f['line'] if not f.get('unlocated') else 'unconfirmed'} · {f['origin']} · {f['role']}",
                "Carried forward from " + f["carriedFrom"]
                if f.get("carriedFrom")
                else "",
                issues.describe(f),
                "Incomplete review" if f.get("unreviewed") else "",
                "Evidence — " + f["evidence"],
                "Impact — " + f["impact"],
                "Recommendation — " + f["fix"],
                "Explanation — " + explanation(f),
                "Detected after Fix it now for "
                + f["afterFix"]["title"]
                + " #"
                + f["afterFix"]["issue"]
                + " in audit "
                + f["afterFix"]["audit"]
                if f.get("afterFix")
                else "",
                "Second opinion — " + f["secondReview"]
                if f.get("secondReview")
                else "",
                "Independent review — " + f["review"] if f.get("review") else "",
                "",
            ]
        )
    lines.append("## Test evidence")
    lines.extend(
        [f"{v['name']} · {v['state']}\n\n{v['summary']}" for v in r["tests"]]
        or ["No isolated tests executed."]
    )
    for test in r["tests"]:
        lines.extend(
            f"- {test['name']} · {c['outcome']} · {c['name']} · {key[:8]}"
            for key, c in test.get("cases", {}).items()
        )
    if r.get("coverage"):
        lines.append("## File coverage")
        for path, checks in r["coverage"].items():
            lines.append(f"- {path} · {checks}")
            for task in r["tasks"]:
                if window := task.get("ranges", {}).get(path):
                    lines.append(
                        f"  - {task['name']} ({task['state']}) · lines {window['firstLine']}–{window['lastLine']} of {window['totalLines']}"
                    )
    lines.append("## Proposed changes")
    for p in r["patches"]:
        lines.extend(
            [
                p["state"] + " · " + p["path"],
                p["rationale"],
                "Test comparison · " + p.get("comparison", "Untested"),
                ("~~~diff\n" + p["diff"] + "\n~~~")
                if p["state"] == "Approved"
                else "Diff withheld pending approval or rejected.",
            ]
        )
    lines.append("## Workflow")
    lines.extend(f"- {t['name']} · {t['state']} {t['model']}" for t in r["tasks"])
    lines.extend(
        [
            "## Model usage",
            "| Agent | Model | Input | Output | Cached |\n| --- | --- | ---: | ---: | ---: |\n"
            + "\n".join(
                f"| {e['name']} | {e.get('provider', 'chatgpt')} · {e['model']} · {e.get('effort', '')} · reported {e.get('reportedModel', 'unverified')} {e.get('identity', '')} · {e.get('cliVersion', '')} {e.get('cliSource', '')} | {e.get('input_tokens', '—')} | {e.get('output_tokens', '—')} | {e.get('cached_input_tokens', '—')} |"
                for e in r["usage"]
            )
            if r["usage"]
            else "No usage measurements.",
            "",
            "Verified means a deterministic check matched. Imported advisories, model opinions and test output need human review. Only a separately confirmed local apply or rollback writes to a source folder.",
        ]
    )
    return "\n\n".join(line.strip() for line in lines if line.strip()) + "\n"


def application(path=None):
    lock = threading.RLock()
    active = {}
    chatting = threading.Event()
    credential_versions = {}
    session = ""

    cli_providers = {
        "claude": ("claude_cli",),
        "codex": ("chatgpt", "ollama", "lmstudio"),
    }

    def connection_version(settings, scans=None):
        providers = {settings.provider}
        if settings.secondary:
            providers.add(settings.secondary.provider)
        generations = [(p, credential_versions.get(p, 0)) for p in sorted(providers)]
        if scans is None:
            scans = {}
        for tool, users in cli_providers.items():
            if providers.intersection(users):
                if tool not in scans:
                    scans[tool] = installations.signatures(tool, db())
                generations.append((tool, scans[tool]))
        return digest(session + json.dumps(generations))

    def approval_version(settings, scans=None):
        return digest(version(settings) + connection_version(settings, scans))

    def resume_consent(run, scans=None):
        if run["mode"] == "Quick":
            return None
        current = connection_version(Settings.model_validate(run["settings"]), scans)
        if run.get("connectionVersion") != current:
            return digest(run["id"] + current)
        return None

    closing = threading.Event()

    @contextmanager
    def accepting_jobs():
        with lock:
            if closing.is_set():
                raise HTTPException(503, "CyberShell is shutting down.")
            yield

    def stop_workers():
        closing.set()
        with lock:
            for stop in active.values():
                stop.set()

    @asynccontextmanager
    async def lifespan(app):
        nonlocal session
        session = os.urandom(16).hex()
        location = path or os.environ.get(
            "CYBERSHELL_DB", str(ROOT / ".cybershell" / "state.sqlite")
        )
        with exclusive_workspace(location):
            closing.clear()
            vault.directory = Path(location).resolve().parent / ".credentials"
            db = Store(location)
            app.state.db = db
            try:
                new_sample = not db.get("project", "sample")
                for key in evaluation.FIXTURES:
                    fixture = evaluation.fixture(key)
                    saved = db.get("project", key)
                    if not saved:
                        db.put("project", key, fixture)
                    elif saved.get("sample") and saved["path"] != fixture["path"]:
                        db.put("project", key, {**saved, "path": fixture["path"]})
                if new_sample:
                    Engine(
                        db, create(db, Audit(project="sample", mode="Quick"))
                    ).execute()
                yield
            finally:
                await asyncio.to_thread(stop_workers)
                # The last worker must finish its checkpoint before another
                # server is allowed to perform crash recovery.
                while active or chatting.is_set():
                    await asyncio.sleep(0.05)
                db.db.close()

    app = FastAPI(
        title="CyberShell",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    app.state.stop_workers = stop_workers

    def db():
        return app.state.db

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # FastAPI's default response can echo sensitive input values.
        return JSONResponse(
            {"detail": "Invalid request. Check the selected fields and approvals."}, 422
        )

    def log_request(request, status):
        endpoint = getattr(request.scope.get("endpoint"), "__name__", "")
        if endpoint not in activity.ACTIONS:
            return
        action = getattr(request.state, "activity", endpoint)
        args = request.path_params
        run = getattr(request.state, "audit", "")
        if not run and request.url.path.startswith("/api/audits/") and status < 400:
            run = args.get("key", "")
        outcome = (
            "Failed" if status >= 500 else "Denied" if status >= 400 else "Completed"
        )
        db().activity.record(
            action,
            outcome,
            run=run,
            provider=getattr(request.state, "provider", args.get("provider", "")),
        )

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
        try:
            response = await call_next(request)
        except Exception:
            log_request(request, 500)
            raise
        log_request(request, response.status_code)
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
        if r["mode"] != "Quick":
            r["connectionVersion"] = connection_version(
                Settings.model_validate(r["settings"])
            )
        r["state"] = "Queued"
        db().put("run", r["id"], r)

        def worker():
            try:
                runner = FixEngine if r.get("fix") else Engine
                runner(db(), r, stop).execute()
            finally:
                with lock:
                    active.pop(r["id"], None)

        active[r["id"]] = stop
        try:
            threading.Thread(target=worker, daemon=True).start()
        except RuntimeError as exc:
            active.pop(r["id"], None)
            r.update(state="Paused", error="Worker unavailable. Resume to retry.")
            db().put("run", r["id"], r)
            raise HTTPException(503, r["error"]) from exc
        return {"id": r["id"]}

    def reviews():
        return {doc["id"]: doc for doc in db().all("issue")}

    def finding(run, issue):
        item = next((f for f in run["findings"] if f["id"] == issue), None)
        if not item:
            raise HTTPException(404, "Unknown finding.")
        return item

    @app.get("/api/audits/{key}/findings/{issue}/history")
    def history(key: str, issue: str):
        r = lookup("run", key)
        item = finding(r, issue)
        identity = issues.key_for(r, item)
        doc = db().get("issue", identity, {})
        return dict(id=identity, history=doc.get("history", []), **issues.status(doc))

    @app.post("/api/audits/{key}/findings/{issue}/decision")
    def decision(key: str, issue: str, req: issues.ReviewDecision):
        with lock:
            r = lookup("run", key)
            item = finding(r, issue)
            if (
                active
                or r.get("fix")
                or r["benchmark"]
                or r["state"] not in issues.FINISHED
                or item["status"] in ("Rejected", "Fixed")
            ):
                raise HTTPException(
                    409,
                    "Select an open finding from a finished audit when the workspace is idle.",
                )
            latest = db().previous(r["project"], "")
            if not latest or latest["id"] != key:
                raise HTTPException(409, "Use the latest audit for this repository.")
            try:
                project = lookup("project", r["project"])
                files, hashes, _ = project_source(db(), project)
                if hashes != r["hashes"] or any(
                    project.get(name) != r.get(name)
                    for name in ("head", "revision", "localVersion")
                ):
                    raise ValueError(
                        "Source changed. Run a new audit before reviewing this finding."
                    )
                if "issueKey" not in item:
                    issues.identify(r, files)
                doc = issues.record(
                    db(),
                    r,
                    item,
                    req.action,
                    req.reason.strip(),
                    owner=req.assignee.strip(),
                    days=req.days,
                    version=req.version,
                )
                db().batch(("run", key, r), doc)
                return issues.status(doc[2])
            except (ValueError, OSError) as exc:
                raise HTTPException(
                    409,
                    str(exc)
                    if type(exc) is ValueError
                    else "Cannot read the original source.",
                ) from exc

    @app.get("/api/activity")
    def recent_activity(
        before: int = Query(default=0, ge=0, le=2**63 - 1),
        limit: int = Query(default=25, ge=1, le=activity.LIMIT),
    ):
        settings = db().settings()
        return {
            **db().activity.recent(before, limit),
            "roles": [
                dict(
                    role=role,
                    enabled=settings.profiles[role].enabled,
                    reads=reads,
                    output=output,
                )
                for role, (reads, output) in policy.PERMISSIONS.items()
            ],
        }

    @app.get("/api/storage")
    def inventory():
        return storage.summary(db())

    def cleanup(req):
        with lock:
            if active or chatting.is_set():
                raise HTTPException(409, "Finish active work before managing storage.")
            try:
                return storage.manage(db(), req)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc

    @app.post("/api/storage/preview")
    def preview_cleanup(req: storage.Selection):
        plan = cleanup(req)
        return {**plan, "previewId": plan["token"]}

    @app.post("/api/storage/clear")
    def clear(req: storage.Confirmation):
        return cleanup(req)

    @app.get("/api/health")
    def health():
        return {"service": "CyberShell", "status": "ready"}

    def chat_data(reader, scope, *args):
        try:
            return reader(db(), scope, *args)
        except LookupError as exc:
            raise HTTPException(404, "Choose a finished audit.") from exc

    @app.get("/api/chat/context")
    def chat_context(scope: str = Query(default="latest", min_length=1, max_length=80)):
        changes = chat_data(chat.disk_changes, scope)
        with lock:
            return chat_data(chat.preview, scope, changes)[0]

    @app.post("/api/chat")
    async def ask_chat(req: chat.Question, request: Request):
        cancelled = threading.Event()

        def respond():
            changes = chat_data(chat.disk_changes, req.scope)
            with accepting_jobs():
                if chatting.is_set():
                    raise HTTPException(409, "A chat reply is already in progress.")
                config = db().settings()
                if req.settingsVersion != approval_version(config):
                    raise HTTPException(
                        409,
                        "The saved connection changed. Check the selected model and send again.",
                    )
                preview, links = chat_data(chat.preview, req.scope, changes)
                if req.contextVersion != preview["contextVersion"]:
                    raise HTTPException(
                        409,
                        "The audit data changed. Review the updated context and send again.",
                    )
                try:
                    chat.validate_input(req)
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from exc
                chatting.set()
            try:
                request.state.provider = config.provider
                deadline = time.monotonic() + config.timeout

                def stop():
                    return (
                        cancelled.is_set()
                        or closing.is_set()
                        or time.monotonic() >= deadline
                    )

                if not stop():
                    try:
                        result = chat.ask(
                            db(), config, req, preview["context"], links, stop
                        )
                    except Blocked as exc:
                        if not stop():
                            raise HTTPException(400, str(exc)) from exc
                    except (
                        ValueError,
                        RuntimeError,
                        OSError,
                        KeyError,
                        TypeError,
                    ) as exc:
                        if not stop():
                            raise HTTPException(
                                502,
                                "No valid reply. Check model access and structured output support in Settings.",
                            ) from exc
                    else:
                        if not stop():
                            return result
                raise HTTPException(504, "Chat stopped or timed out.")
            finally:
                chatting.clear()

        async def watch_disconnect():
            # FastAPI has consumed the JSON body. Wait on the ASGI channel directly
            # so middleware cannot hide cancellation between polling intervals.
            while True:
                if (await request.receive())["type"] == "http.disconnect":
                    cancelled.set()
                    return

        watcher = asyncio.create_task(watch_disconnect())
        try:
            return await asyncio.to_thread(respond)
        finally:
            cancelled.set()
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)

    @app.get("/api/state")
    def state(compact: bool = False, focus: str = "", history: int = -1):
        runs = sorted(db().all("run"), key=lambda r: -r["started"])
        records = reviews()
        with lock:
            config = db().settings()
            scans = {}
            approval = approval_version(config, scans)
            benchmark_approval = approval_version(Settings(), scans)
            for run in runs:
                if run["state"] == "Paused":
                    run["resumeConsent"] = resume_consent(run, scans)
        projects = [
            {k: v for k, v in p.items() if k != "advisories"}
            for p in db().all("project")
        ]
        return dict(
            projects=sorted(
                projects, key=lambda p: p["id"] in ("sample-tickets", "sample-ledger")
            ),
            runs=list(workspace_runs(runs, records, focus, history))
            if compact
            else [public(r, records) for r in runs],
            settings=config,
            version=__version__,
            settingsVersion=approval,
            configVersion=version(config),
            benchmarkVersion=benchmark_approval,
            skills=registry(),
        )

    @app.post("/api/keys/{provider}")
    async def key_update(provider: Cloud, request: Request):
        # Read manually so validation errors never echo submitted credentials.
        try:
            body = await request.json()

            def update():
                with lock:
                    if active or chatting.is_set():
                        raise HTTPException(
                            409, "Wait for the active workflow before changing keys."
                        )
                    if not isinstance(body, dict) or set(body) - {
                        "key",
                        "persist",
                        "forget",
                    }:
                        raise ValueError()
                    request.state.activity = (
                        "key_forget"
                        if body.get("forget")
                        else "key_save"
                        if body.get("persist")
                        else "key_session"
                    )
                    cloud.set_key(
                        provider,
                        body["key"],
                        persist=body.get("persist", False),
                        forget=body.get("forget", False),
                    )
                    credential_versions[provider] = (
                        credential_versions.get(provider, 0) + 1
                    )
                    db().put("manual_models", provider, {})
                    if provider == "anthropic":
                        credential_versions["claude_cli"] = (
                            credential_versions.get("claude_cli", 0) + 1
                        )
                        db().put("manual_models", "claude_cli", {})
                    return {"configured": body["key"] is not None}

            return await asyncio.to_thread(update)
        except vault.Unavailable as exc:
            raise HTTPException(409, str(exc)) from None
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(400, "Enter a valid API key without spaces.") from exc

    @app.get("/api/installations")
    def installed(refresh: bool = False):
        return {
            tool: installations.inventory(tool, db(), refresh=refresh)
            for tool in installations.TOOLS
        }

    @app.post("/api/installations")
    def choose_cli(req: CliChoice):
        with lock:
            if active or chatting.is_set():
                raise HTTPException(
                    409, "Wait for the active workflow before changing CLI versions."
                )
            info = installations.inventory(req.tool, db(), refresh=True)
            if info["locked"]:
                raise HTTPException(
                    409, "An environment override controls this installation."
                )
            if req.pin and not any(item["id"] == req.pin for item in info["choices"]):
                raise HTTPException(
                    409, "Installation unavailable. Rescan and choose another version."
                )
            db().put("cli", req.tool, req.pin)
            for provider in cli_providers[req.tool]:
                credential_versions[provider] = credential_versions.get(provider, 0) + 1
            return installed()

    @app.get("/api/runtime")
    def runtime(provider: Provider = "chatgpt"):
        return model_options(status(provider, cli=selected_cli(provider, db())), db())

    @app.post("/api/runtime/test")
    def test_model(req: ModelTest, request: Request):
        request.state.provider = req.provider
        if any(redact(s) != s for s in (req.model, req.effort)):
            raise HTTPException(400, "Use the API key field for credentials.")
        config = Settings(**req.model_dump(exclude={"manual"}))
        with lock:
            generation = credential_versions.get(req.provider, 0)
        tester = Codex(db(), probe=True, manual=req.manual)
        start = time.monotonic()
        try:
            _, usage = tester.invoke(
                "Orchestrator",
                {
                    "allowed": [],
                    "paths": [],
                    "task": "Connection check only. Return strategy Ready and no agents.",
                },
                config,
                lambda: time.monotonic() - start >= 90,
            )
        except Blocked as exc:
            raise HTTPException(400, str(exc)) from exc
        except (ValueError, RuntimeError, OSError) as exc:
            raise HTTPException(
                400,
                "No valid structured reply. Check model support, sign-in, CLI version or timeout.",
            ) from exc
        with lock:
            if generation != credential_versions.get(req.provider, 0):
                raise HTTPException(
                    409,
                    "The connection changed during the test. Test again with the current settings.",
                )
            if req.manual and tester.unlisted:
                verified = db().get("manual_models", req.provider, {})
                if db().get("manual_scope", req.provider, "") != tester.scope:
                    verified = {}
                efforts = verified.setdefault(req.model, [])
                if req.effort not in efforts:
                    efforts.append(req.effort)
                db().batch(
                    ("manual_models", req.provider, verified),
                    ("manual_scope", req.provider, tester.scope),
                )
        return dict(
            seconds=round(time.monotonic() - start, 1),
            model=req.model,
            effort=req.effort,
            usage=usage,
        )

    @app.post("/api/settings")
    def save(payload: SettingsWrite):
        value = Settings.model_validate(payload.model_dump())

        def require_current():
            current = db().settings()
            if version(current) != payload.configVersion:
                raise HTTPException(
                    409,
                    "Settings changed in another tab. Reload the saved settings before editing again.",
                )
            return current

        fields = [value.model, value.effort]
        if value.secondary:
            fields.extend([value.secondary.model, value.secondary.effort])
        for profile in value.profiles.values():
            fields.extend([profile.guidance, profile.model, profile.effort])
        if any(redact(s) != s for s in fields):
            raise HTTPException(
                400,
                "Remove possible credentials from model settings. Use the API key field.",
            )
        with lock:
            previous = require_current()
            generation = connection_version(value)
        if value.secondary and value.secondary != previous.secondary:
            try:
                validate(
                    runtime(value.secondary.provider),
                    value.secondary.model,
                    value.secondary.effort,
                )
            except Blocked as exc:
                raise HTTPException(400, str(exc)) from exc
        if (
            previous.provider != value.provider
            or previous.model != value.model
            or previous.effort != value.effort
            or any(
                value.selection(role) != previous.selection(role)
                for role in value.profiles
            )
        ):
            health = runtime(value.provider)
            try:
                validate(health, value.model, value.effort)
                for role, p in value.profiles.items():
                    if p.enabled:
                        validate(health, *value.selection(role))
            except Blocked as exc:
                raise HTTPException(400, str(exc)) from exc
        with lock:
            require_current()
            if generation != connection_version(value):
                raise HTTPException(
                    409,
                    "Connection changed during validation. Review your selection and save again.",
                )
            db().put("config", "active", value.model_dump())
        return value

    @app.post("/api/projects")
    def add(req: Import):
        try:
            raw = req.path.strip()
            if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
                raw = raw[1:-1]
            path = repository(raw)
            snapshot(path, include_untracked=req.includeUntracked)
        except (OSError, ValueError) as exc:
            raise HTTPException(
                400,
                str(exc) if isinstance(exc, ValueError) else "Directory unavailable.",
            ) from exc
        with lock:
            for p in db().all("project"):
                if Path(p["path"]) == path:
                    if req.includeUntracked != p.get("includeUntracked", False):
                        if (
                            p.get("head")
                            or p.get("pendingLocal")
                            or p.get("sample")
                            or active
                        ):
                            raise HTTPException(
                                409,
                                "Finish active work and clear pending changes before changing file scope.",
                            )
                        p["includeUntracked"] = req.includeUntracked
                        db().put("project", p["id"], p)
                    return {"id": p["id"]}
            key = identifier()
            db().put(
                "project",
                key,
                dict(
                    id=key,
                    name=path.name,
                    path=str(path),
                    gitPrefix=checkout_prefix(path),
                    sample=False,
                    includeUntracked=req.includeUntracked,
                ),
            )
        return {"id": key}

    @app.post("/api/projects/github")
    def add_github(req: GitHubImport):
        try:
            name, sha, source = (
                github.fetch_authenticated(req.url)
                if req.authenticated
                else github.fetch(req.url)
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        with lock:
            old = next(
                (
                    p
                    for p in db().all("project")
                    if p.get("github") and p["name"].casefold() == name.casefold()
                ),
                None,
            )
            if (
                old
                and bool(old.get("authenticated")) == req.authenticated
                and old["revision"] == sha
                and old.get("filtered")
                and old.get("parserVersion") == languages.VERSION
            ):
                return {"id": old["id"], "revision": sha}
            if old and old.get("head"):
                raise HTTPException(
                    409,
                    "Save your edits, then choose Export → Restore original source before reimporting.",
                )
            if old and any(
                lookup("run", job)["project"] == old["id"] for job in active
            ):
                raise HTTPException(
                    409,
                    "Wait for this repository’s audit to finish before updating its snapshot.",
                )
            key = old["id"] if old else identifier()
            ref = key + "." + sha
            imported = dict(
                id=key,
                name=name,
                path="https://github.com/" + name,
                github=True,
                authenticated=req.authenticated,
                filtered=True,
                parserVersion=languages.VERSION,
                sample=False,
                revision=sha,
                archive=ref,
            )
            db().batch(
                ("archive", ref, source),
                ("project", key, imported),
                *issues.superseded(db(), imported),
            )
            return {"id": key, "revision": sha}

    @app.get("/api/projects/{key}/scope")
    def scope(key: str):
        try:
            files, hashes, summary = project_source(db(), lookup("project", key))
            return dict(
                paths=sorted(files),
                maskedPython=any(
                    p.endswith(".py") and "[REDACTED]" in s.splitlines()
                    for p, s in files.items()
                ),
                saved=[
                    {k: v for k, v in s.items() if k != "source"}
                    for s in retained.saved(db(), key)
                ],
                coverage={p: languages.coverage(p) for p in sorted(files)},
                ruleMenu=languages.rule_menu(files),
                scope=scope_id(hashes),
                policy=summary.get("policy"),
                excluded=summary["skipped"],
                exclusions=summary.get("exclusions", {}),
            )
        except (OSError, ValueError) as exc:
            raise HTTPException(
                409,
                str(exc) if type(exc) is ValueError else "Unable to read the source.",
            ) from exc

    def read_snapshot(key, audit):
        """Source and graph use the same filtered revision and isolated edits."""
        project = lookup("project", key)
        previous = lookup("run", audit) if audit else None
        if previous and previous["project"] != key:
            raise HTTPException(404, "Audit does not belong to this repository.")
        if previous:
            project["head"] = (
                previous["id"]
                if previous.get("fix") and db().get("copy", previous["id"])
                else previous.get("head")
            )
        if previous and previous.get("revision") and project.get("github"):
            project["archive"] = key + "." + previous["revision"]
        try:
            files, hashes, _ = project_source(db(), project, historical=bool(previous))
        except (OSError, ValueError) as exc:
            raise HTTPException(
                409,
                "Cannot read the source folder. Check the local path and file limits.",
            ) from exc
        return files, hashes, previous

    @app.get("/api/projects/{key}/graph")
    def file_graph(key: str, audit: str | None = None):
        files, hashes, previous = read_snapshot(key, audit)
        matches = None
        if previous:
            expected = previous["hashes"].copy()
            if previous.get("fix"):
                for path, edit in db().get("copy", previous["id"], {}).items():
                    expected[path] = digest(edit["text"])
            matches = hashes == expected
        return dict(graph.build(files), scope=scope_id(hashes), matchesAudit=matches)

    @app.get("/api/projects/{key}/source")
    def source(key: str, file: str | None = None, audit: str | None = None):
        files, hashes, previous = read_snapshot(key, audit)
        paths = sorted(files, key=str.casefold)
        selected = paths[0] if file is None else file
        if selected not in files:
            raise HTTPException(
                404, "This file is missing or excluded from the current snapshot."
            )
        expected = previous["hashes"].get(selected) if previous else None
        if previous and previous.get("fix"):
            edit = db().get("copy", previous["id"], {}).get(selected)
            if edit:
                expected = digest(edit["text"])
        return {
            "paths": paths,
            "path": selected,
            "language": language(selected),
            "text": files[selected],
            "changed": bool(previous and expected != hashes[selected]),
        }

    @app.post("/api/projects/{key}/trivy")
    def import_report(key: str, data: dict):
        project = lookup("project", key)
        try:
            files, hashes, _ = project_source(db(), project)
            items = trivy(data, files)
            for item in items:
                item["sourceHash"] = hashes[item["path"]]
                item["revision"] = project.get("revision")
        except (TypeError, KeyError, ValueError, OSError, AttributeError) as exc:
            raise HTTPException(400, "Cannot read this Trivy report.") from exc
        if not items:
            raise HTTPException(
                400, "No supported advisories matched relative file paths."
            )
        with lock:
            if lookup("project", key) != project:
                raise HTTPException(
                    409, "Repository was updated. Recheck the target commit."
                )
            project.update(advisories=items, imported=len(items))
            db().put("project", key, project)
        return {"count": len(items)}

    @app.post("/api/projects/{key}/restore")
    def restore(key: str, req: dict):
        with lock:
            project = lookup("project", key)
            if (
                active
                or project.get("pendingLocal")
                or not project.get("head")
                or req.get("head") != project["head"]
            ):
                raise HTTPException(
                    409, "Working copy changed or busy. Refresh and retry."
                )
            original = local_changes.reopened(db(), project.pop("head"))
            project.pop("advisories", None)
            project.pop("imported", None)
            db().batch(
                ("project", key, project), *original, *issues.superseded(db(), project)
            )
            return {"id": key}

    def local_operation(key, action):
        with lock:
            if active:
                raise HTTPException(409, "Wait for the current workflow to finish.")
            try:
                return action(db(), lookup("project", key))
            except (ValueError, OSError) as exc:
                raise HTTPException(
                    409,
                    str(exc)
                    if type(exc) in (ValueError, local_changes.WriteConflict)
                    else "Cannot read or replace a local file. Check access and close other editors before retrying.",
                ) from exc

    @app.get("/api/projects/{key}/local")
    def preview_local(key: str):
        return local_operation(
            key, lambda store, project: local_changes.preflight(store, project)[0]
        )

    @app.post("/api/projects/{key}/local/apply")
    def write_local(key: str, req: ApplyLocal):
        return local_operation(
            key,
            lambda store, project: local_changes.apply(
                store, project, req.head, req.review
            ),
        )

    @app.post("/api/projects/{key}/local/rollback")
    def rollback_local(key: str, req: UndoLocal):
        return local_operation(
            key,
            lambda store, project: local_changes.rollback(store, project, req.backup),
        )

    @app.get("/api/projects/{key}/delivery")
    def handoff(key: str):
        try:
            return delivery.details(db(), lookup("project", key))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/projects/{key}/export")
    def archive(
        key: str,
        head: str = "",
        revision: str = "",
        preview: bool = False,
        authenticated: bool = False,
        scope: str = "",
    ):
        project = lookup("project", key)
        if (
            project.get("pendingLocal")
            or head != project.get("head", "")
            or authenticated != bool(project.get("authenticated"))
            or revision != project.get("revision", "")
        ):
            raise HTTPException(409, "The source changed. Reopen Export.")
        try:
            content, omitted = delivery.export_zip(db(), project)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            raise HTTPException(
                409,
                str(exc)
                if type(exc) is ValueError
                else "Unable to read the export source.",
            ) from exc
        fingerprint = hashlib.sha256(content).hexdigest()
        if preview:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                return dict(paths=z.namelist(), excluded=omitted, scope=fingerprint)
        if scope and scope != fingerprint:
            raise HTTPException(
                409, "ZIP contents changed. Preview the file list again."
            )
        return Response(
            content,
            media_type="application/zip",
            headers={
                "Content-Disposition": f"attachment; filename=cybershell-{key}.zip",
                "X-Omitted": str(omitted),
            },
        )

    @app.post("/api/projects/{key}/publish")
    def publish(key: str, confirmation: dict):
        with lock:
            project = lookup("project", key)
            try:
                return delivery.publish(db(), project, confirmation)
            except (ValueError, KeyError, OSError, TypeError) as exc:
                raise HTTPException(
                    409,
                    str(exc)
                    if type(exc) is ValueError
                    else "Unexpected GitHub response. Check the branch.",
                ) from exc

    @app.post("/api/audits/{key}/fix/{issue}")
    def fix(key: str, issue: str, req: FixRequest, request: Request):
        with accepting_jobs():
            if active or req.settingsVersion != approval_version(db().settings()):
                raise HTTPException(
                    409, "Wait for active work or refresh your settings."
                )
            try:
                run = start_fix(db(), lookup("run", key), issue, req)
                request.state.audit = run["id"]
                return launch(run)
            except (ValueError, OSError) as exc:
                raise HTTPException(
                    409,
                    str(exc)
                    if type(exc) is ValueError
                    else "Cannot prepare a fix for this source.",
                ) from exc

    @app.post("/api/audits")
    def start(req: Audit, request: Request):
        with accepting_jobs():
            if active:
                raise HTTPException(409, "Wait for the active audit or cancel it.")
            if req.mode != "Quick" and not req.benchmark:
                if (
                    db().settings().secondary
                    and req.mode != "Solo"
                    and (req.calls or db().settings().calls) < 3
                ):
                    raise HTTPException(
                        400,
                        "Allow at least three calls for the coordinator and both reviewers.",
                    )
                if req.sourceHead != lookup("project", req.project).get("head"):
                    raise HTTPException(409, "Working copy changed. Reload first.")
                if not req.consent:
                    raise HTTPException(
                        400, "Confirm the selected model connection before starting."
                    )
                if req.settingsVersion != approval_version(
                    db().settings()
                ) or req.sourceRevision != lookup("project", req.project).get(
                    "revision"
                ):
                    raise HTTPException(
                        409,
                        "The provider, settings or repository changed. Reload and review the audit again.",
                    )
            try:
                run = create(db(), req, persist=False)
                if (
                    req.mode != "Quick"
                    and req.benchmark
                    and req.settingsVersion != approval_version(Settings())
                ):
                    raise HTTPException(
                        409,
                        "Benchmark connection changed. Refresh and review the selected connection.",
                    )
                request.state.audit = run["id"]
                return launch(run)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

    @app.post("/api/audits/{key}/resume")
    def resume(key: str, req: Resume):
        with accepting_jobs():
            r = lookup("run", key)
            if r["state"] != "Paused" or active:
                raise HTTPException(409, "Only paused audits can resume when idle.")
            required = resume_consent(r)
            if required and req.connectionConsent != required:
                raise HTTPException(
                    409,
                    "Model connection changed. Review and confirm it again before resuming.",
                )
            minimum = resume_extra(r)
            if minimum is None or req.extra < minimum:
                raise HTTPException(
                    409,
                    "Retry needs additional model calls. Review the budget before resuming.",
                )
            if req.extra and (
                r["benchmark"] or r["settings"]["calls"] + req.extra > 24
            ):
                raise HTTPException(400, "Budget extension unavailable.")
            if required:
                r["events"].append(
                    dict(
                        at=time.time(),
                        message="User confirmed the current model connections before resuming",
                    )
                )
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
                for task in r["tasks"]:
                    if task["state"] in ("Paused", "Waiting", "Running"):
                        task["state"] = "Cancelled"
                r["events"].append(dict(at=time.time(), message="Cancelled"))
                db().put("run", key, r)
        return {"id": key}

    @app.get("/api/audits/{key}/patch/{issue}")
    def download_patch(key: str, issue: str):
        run = lookup("run", key)
        patch = next((p for p in run["patches"] if p["id"] == issue), None)
        if not patch or patch["state"] != "Approved" or run["state"] != "Completed":
            raise HTTPException(409, "Approve the patch before downloading it.")
        try:
            return {
                "diff": delivery.individual_patch(
                    lookup("project", run["project"]), patch
                )
            }
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/audits/{key}/patch/{issue}")
    def decide(key: str, issue: str, decision: Decision, request: Request):
        request.state.activity = (
            "approve_patch" if decision.state == "Approved" else "reject_patch"
        )
        with lock:
            r = lookup("run", key)
            patch = next((p for p in r["patches"] if p["id"] == issue), None)
            if not patch or patch["state"] != "Pending" or r["state"] != "Completed":
                raise HTTPException(409, "No pending proposal on a completed run.")
            if decision.state == "Approved":
                parent = lookup("run", r["fix"]["audit"]) if r.get("fix") else r
                target = finding(parent, issue)
                if issues.status(db().get("issue", issues.key_for(parent, target), {}))[
                    "state"
                ] in ("Dismissed", "Risk accepted"):
                    raise HTTPException(
                        409, "Reopen this finding before approving changes."
                    )
            patch["state"] = decision.state
            r["events"].append(
                dict(at=time.time(), message=f"{issue} · {decision.state} by user")
            )
            if r.get("fix"):
                if decision.state == "Approved":
                    if active:
                        raise HTTPException(
                            409, "Wait for the active workflow to finish."
                        )
                    try:
                        promote(db(), r)
                    except (ValueError, OSError) as exc:
                        raise HTTPException(
                            409, "Working copy changed. Run a fresh audit."
                        ) from exc
                    return {"state": decision.state}
                r["fix"]["outcome"] = "Rejected by user. Working copy unchanged."
            parent = lookup("run", r["fix"]["audit"]) if r.get("fix") else r
            target = finding(parent, issue)
            db().batch(
                ("run", key, r),
                issues.record(
                    db(), parent, target, "Patch " + decision.state.lower(), via=key
                ),
            )
            return {"state": decision.state}

    @app.get("/api/audits/{key}/events")
    async def stream(key: str):
        lookup("run", key)

        async def changes():
            last = None
            while not closing.is_set():
                r = public(lookup("run", key), reviews())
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
            report(public(lookup("run", key), reviews())),
            headers={"Content-Disposition": "attachment; filename=cybershell-audit.md"},
        )

    @app.post("/api/audits/{key}/keep")
    def save_test(key: str, req: retained.Save):
        with lock:
            run = lookup("run", key)
            lookup("project", run["project"])
            try:
                return retained.keep(db(), run, req)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc

    @app.get("/api/projects/{project}/saved-tests")
    def list_suites(project: str):
        lookup("project", project)
        return retained.saved(db(), project)

    @app.post("/api/projects/{project}/saved-tests/{test}/remove")
    def remove_suite(project: str, test: str, req: retained.Remove):
        with lock:
            lookup("project", project)
            suites = retained.saved(db(), project)
            remaining = [s for s in suites if s["id"] != test]
            if len(remaining) == len(suites):
                raise HTTPException(409, "Test already removed.")
            db().put("suites", project, remaining)
            return {"removed": True}

    def download_evidence(data):
        return Response(
            evidence.bundle(data),
            media_type="application/zip",
            headers={
                "Content-Disposition": "attachment; filename=cybershell-evidence.zip"
            },
        )

    @app.get("/api/audits/{key}/evidence")
    def evidence_export(key: str):
        with lock:
            run = lookup("run", key)
            if run["state"] not in issues.FINISHED:
                raise HTTPException(409, "Wait until this audit finishes.")
            return download_evidence(evidence.audit(run, reviews()))

    previews = {}
    comparing = threading.Lock()

    @app.post("/api/pulls")
    def compare_pr(req: PRReview):
        if not comparing.acquire(blocking=False):
            raise HTTPException(409, "Another review is still running.")
        try:
            result = compare.review(req.url, req.blockAt or db().settings().blockAt)
            with lock:
                if len(previews) >= 4:
                    previews.pop(next(iter(previews)))
                previews[result["reviewId"]] = (time.monotonic(), result)
            return result
        except (ValueError, OSError) as exc:
            raise HTTPException(
                400,
                str(exc) if type(exc) is ValueError else "Cannot read pull request.",
            ) from exc
        finally:
            comparing.release()

    def preview(token):
        start, result = previews.get(token, (0, None))
        if not result or time.monotonic() - start > 1200:
            raise HTTPException(409, "Review this pull request again. Preview expired.")
        return result

    @app.get("/api/pulls/{token}/evidence")
    def pr_evidence(token: str):
        with lock:
            return download_evidence(preview(token))

    @app.post("/api/pulls/{token}/publish")
    def publish_pr(token: str, req: PostReview):
        with lock:
            result = preview(token)
            if result["repo"] + "#" + result["number"] != req.confirm:
                raise HTTPException(409, "Confirm the destination.")
            previews.pop(token)
        try:
            compare.publish(result, req.confirm)
            return {"posted": True}
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    measuring = threading.Lock()

    @app.get("/api/evaluation/accuracy")
    def accuracy():
        from benchmarks.accuracy import recorded

        return recorded()

    @app.post("/api/evaluation/accuracy")
    def measure_accuracy():
        from benchmarks.accuracy import run

        if not measuring.acquire(False):
            raise HTTPException(409, "A measurement is already running.")
        try:
            return run()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        finally:
            measuring.release()

    @app.get("/api/evaluation/reviewers")
    def reviewers():
        from benchmarks.reviewers import recorded

        return recorded()

    @app.get("/api/evaluation")
    def recorded_evaluation():
        return json.loads(
            (ROOT / "docs/evaluation-results.json").read_text(encoding="utf8")
        )

    @app.get("/api/evaluation/report.md")
    def evaluation_report():
        return PlainTextResponse(
            (ROOT / "docs/evaluation-results.md").read_text(encoding="utf8"),
            headers={
                "Content-Disposition": "attachment; filename=cybershell-evaluation.md"
            },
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
