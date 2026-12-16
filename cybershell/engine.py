"""Explicit staged dependency graph. Completed nodes survive restarts and usage pauses."""

import ast
import difflib
import json
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import evaluation, evidence, issues, languages, policy, retained, semantics
from .models import SPECIALISTS, Audit, Settings
from .runtime import Blocked, Codex
from .snapshot import (
    MANIFESTS,
    analyze,
    checked,
    context_windows,
    digest,
    project_source,
    redact,
    scope_id,
    visible,
)
from .tools import combined, compare_tests, run_tests


def reserved_calls(run, task, budget):
    """Keep room for verification when dispatching or retrying a model."""
    secondary = bool(run["settings"].get("secondary"))
    if run.get("fix"):
        if task["name"] == "Targeted fix":
            return 1 + int(secondary)
        return int(secondary and task["name"] == "Self-review")
    if (
        task["role"] in SPECIALISTS
        and run["mode"] != "Solo"
        and not task["name"].endswith("follow-up")
    ):
        return 1 + int(secondary) if budget >= 3 else 0
    return int(secondary and task["name"] == "Verification")


def resume_extra(run):
    """Calculate the smallest explicit increase that lets paused calls retry."""
    waiting = [
        t
        for t in run["tasks"]
        if (t["state"] == "Paused" or (run.get("fix") and t["state"] == "Skipped"))
        and t.get("role")
        and t.get("contextDigest")
    ]
    if not waiting:
        return 0
    for extra in range(11):
        budget = run["settings"]["calls"] + extra
        if budget > 24 or (extra and run["benchmark"]):
            break
        if (
            run["calls"]
            + len(waiting)
            + max(reserved_calls(run, t, budget) for t in waiting)
            <= budget
        ):
            return extra
    return None


def identifier():
    return uuid.uuid4().hex[:12]


def create(store, req: Audit, *, persist=True):
    project = store.get("project", req.project)
    if not project:
        raise ValueError("Choose a repository.")
    if req.benchmark and (
        project["path"] != evaluation.fixture(req.project)["path"]
        or req.mode not in evaluation.MODES
        or req.calls is not None
        or req.generatedTests
        or req.incremental
        or req.tests
        or req.savedTests
        or req.javaCheck
        or req.webCheck != "off"
    ):
        raise ValueError("Benchmarks use the unchanged sample and fixed settings.")
    if req.mode != "Quick" and not req.consent:
        raise ValueError("Confirm sending bounded context to Codex.")
    if req.generatedTests and (not req.tests or req.mode == "Quick"):
        raise ValueError("Generated tests require a model review and isolated pytest.")
    if req.savedTests and not req.tests:
        raise ValueError("Saved tests require isolated pytest.")
    config = Settings() if req.benchmark else store.settings()
    if req.calls and not req.benchmark:
        config.calls = req.calls
    if req.mode == "Solo" and not config.profiles["QA"].enabled:
        raise ValueError("Enable QA before starting a solo audit.")
    if req.mode == "Solo":
        config.calls = 1
    run = dict(
        **{**req.model_dump(exclude={"tests"}), "calls": 0},
        id=identifier(),
        name=project["name"],
        head=None if req.benchmark else project.get("head"),
        revision=project.get("revision"),
        localVersion=project.get("localVersion"),
        started=time.time(),
        retained=retained.selection(store, req.project, req.savedTests),
        tools=evidence.versions(),
        executeTests=req.tests or req.javaCheck or req.webCheck != "off",
        executePython=req.tests,
        duration=0,
        state="Queued",
        error="",
        events=[],
        tasks=[],
        findings=[],
        patches=[],
        tests=[],
        settings=config.model_dump(),
        architecture={},
        hashes={},
        results={},
        metrics={},
        strategy="",
        generated="",
        usage=[],
    )
    if persist:
        store.put("run", run["id"], run)
    return run


LOCAL_ORIGINS = {"Local checks", "TypeScript compiler", "Java compiler"}


def project_checks(run):
    return run.get("javaCheck", False) or run.get("webCheck", "off") != "off"


def merge(findings, item):
    key = digest(f"{item['path']}:{item['line']}:{item['title']}")[:10]
    if any(
        i["id"] == key
        or (
            i["path"] == item["path"]
            and i["line"] == item["line"]
            and i["role"] == item["role"]
            and not (item["origin"] in LOCAL_ORIGINS and i["origin"] in LOCAL_ORIGINS)
            and item["origin"] != "Trivy import"
            and i["origin"] != "Trivy import"
        )
        for i in findings
    ):
        return
    findings.append(dict(item, id=key))


def unified(path, before, after):
    lines = difflib.unified_diff(
        before.splitlines(True), after.splitlines(True), "a/" + path, "b/" + path
    )
    return "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        for line in lines
    )


def patch_checks(
    path, files, literal_modules=(), previous=None, *, syntax_repair=False
):
    """Use the full local snapshot for both Deep proposals and targeted repairs."""
    items = analyze(path, files[path])
    if previous is not None and any(i["title"] == "Python syntax error" for i in items):
        return items, {}, False
    if not path.endswith(".py"):
        return items, {}, True
    index = semantics.Project(files, literal_modules)
    if (
        syntax_repair
        and previous is None
        and any(i["title"] == "Python syntax error" for i in items)
    ):
        # Only the original, targeted syntax failure is expected. Recheck all
        # callers against the proposed, parseable module before approval.
        index.incomplete.discard(path)
        index.unavailable.discard(path)
    callers = {p for p, deps in index.dependencies.items() if path in deps}
    for p in sorted(callers | {path}):
        items.extend(index.check(p, (previous or {}).get(p)))
        if len(items) > 50:
            return items, index.references, False
    return items, index.references, not index.incomplete


def patches(findings, changes, files, literal_modules=()):
    results = []
    for change in changes[:6]:
        f = next(
            (
                i
                for i in findings
                if i["id"] == change["id"] and i["status"] == "Verified"
            ),
            None,
        )
        if (
            not f
            or Path(f["path"]).name in MANIFESTS
            or any(c["id"] == f["id"] for c in results)
        ):
            continue
        path = f["path"]
        source = files.get(path, "")
        old, new = change["original"], change["replacement"]
        if (
            not old
            or old == new
            or source.count(old) != 1
            or len(old) + len(new) > 5000
            or languages.suppresses_checks(path, new)
            or "[REDACTED]" in new
            or redact(source.replace(old, new, 1)) != source.replace(old, new, 1)
        ):
            continue
        start = source[: source.index(old)].count("\n") + 1
        if not start <= f["line"] <= start + old.count("\n"):
            continue
        after = source.replace(old, new, 1)
        try:
            if path.endswith(".json"):
                json.loads(after)
            before_checks, refs, base_ok = patch_checks(
                path,
                files,
                literal_modules,
                syntax_repair=f["title"] == "Python syntax error",
            )
            after_checks, _, checks_ok = patch_checks(
                path, {**files, path: after}, literal_modules, refs
            )
            if not (base_ok and checks_ok):
                continue

            def counts(results):
                return Counter(
                    (i["path"], i["title"], i.get("ruleContext")) for i in results
                )

            if (
                len(before_checks) > 50
                or len(after_checks) > 50
                or counts(after_checks) - counts(before_checks)
                or any(i["title"] == f["title"] for i in after_checks)
            ):
                continue
        except (SyntaxError, ValueError, RecursionError):
            continue
        diff = unified(path, source, after)
        results.append(
            dict(
                id=f["id"],
                path=path,
                before=old,
                after=new,
                beforeHash=digest(source),
                afterHash=digest(after),
                diff=diff,
                rationale=redact(change["rationale"])[:1200],
                state="Pending",
                test=None,
            )
        )
    return results


def reconcile(run, previous):
    """Retain unresolved evidence without passing old observations to this run’s models."""
    old = previous["findings"] if previous else []
    current = {
        issues.key_for(run, i)
        for i in run["findings"]
        if i["status"] not in ("Rejected", "Fixed")
    }
    prior = {
        issues.key_for(previous, i)
        for i in old
        if i["status"] not in ("Rejected", "Fixed")
    }
    counts = dict(
        added=len(current - prior),
        persistent=len(current & prior),
        carried=0,
        resolved=0,
        outOfScope=0,
        unconfirmed=0,
    )
    run["delta"] = counts
    for item in old:
        if issues.key_for(previous, item) not in prior - current:
            continue
        path = item["path"]
        if path not in run["hashes"]:
            counts["outOfScope"] += 1
        elif any(
            issues.key_for(run, i) == issues.key_for(previous, item)
            or i["id"] == item["id"]
            for i in run["findings"]
        ) or (
            item["origin"] == "Trivy import"
            and (
                item.get("sourceHash") != run["hashes"][path]
                or item.get("revision") != run.get("revision")
            )
        ):
            counts["unconfirmed"] += 1
        elif run["incremental"] and run["coverage"].get(path) == "Unchanged":
            run["findings"].append(
                dict(item, carriedFrom=item.get("carriedFrom", previous["id"]))
            )
            counts["carried"] += 1
        elif (
            item["origin"] == "Local checks"
            and run["mode"] != "Solo"
            and not run.get("truncated")
            and not run.get("coverage", {})
            .get(path, "")
            .startswith(
                (
                    "Parser unavailable",
                    "SQL checks incomplete",
                    "Python checks incomplete",
                    "Masking only",
                )
            )
        ):
            counts["resolved"] += 1
        else:
            counts["unconfirmed"] += 1


class Engine:
    def __init__(self, db, run, cancel=None, runtime=None):
        self.db, self.r = db, run
        self.cancel = cancel or threading.Event()
        self.runtime = runtime or Codex(db)
        self.cfg = Settings.model_validate(run["settings"])
        self.lock = threading.RLock()
        self.halt = threading.Event()
        self.last_steps = {}

    def limit(self, message, *, inconclusive=False):
        with self.lock:
            reasons = self.r.setdefault("limitations", [])
            if message not in reasons:
                reasons.append(message)
            if inconclusive:
                self.r["inconclusive"] = True

    def event(self, message, *, updates=()):
        with self.lock:
            self.r["events"].append({"at": time.time(), "message": message})
            self.r["duration"] = round(self.elapsed + time.monotonic() - self.start, 3)
            # Replay is an event-indexed series of task deltas. Never copy model
            # payloads, source excerpts or prompts into the timeline.
            changes = {}
            for task in self.r["tasks"]:
                step = {
                    k: task[k]
                    for k in ("state", "seconds", "startedOffset", "attempts")
                    if k in task
                }
                if self.last_steps.get(task["name"]) != step:
                    changes[task["name"]] = step
                    self.last_steps[task["name"]] = step
            self.r.setdefault("timeline", []).append(
                dict(
                    event=len(self.r["events"]) - 1,
                    elapsed=self.r["duration"],
                    changes=changes,
                    usage=len(self.r["usage"]),
                    findings=len(self.r["findings"]),
                )
            )
            if updates:
                self.db.batch(("run", self.r["id"], self.r), *updates)
            else:
                self.db.put("run", self.r["id"], self.r)

    def check(self):
        if self.cancel.is_set() or self.halt.is_set():
            raise InterruptedError()

    def node(self, name, parents, role=None):
        with self.lock:
            task = next((t for t in self.r["tasks"] if t["name"] == name), None)
            if not task:
                task = dict(
                    name=name,
                    parents=parents,
                    role=role,
                    state="Waiting",
                    model=self.cfg.selection(role)[0] if role else "",
                    seconds=0,
                )
                self.r["tasks"].append(task)
            return task

    def begin_task(self, task):
        task.update(
            state="Running",
            startedOffset=round(self.elapsed + time.monotonic() - self.start, 3),
        )

    def finish_local(self, task):
        task.update(
            state="Completed",
            seconds=max(
                0,
                round(
                    self.elapsed
                    + time.monotonic()
                    - self.start
                    - task["startedOffset"],
                    3,
                ),
            ),
        )

    def invoke(self, name, role, parents, context, secondary=False):
        action = "secondary" if secondary else "agent"
        record = self.db.activity.record
        try:
            prepared = policy.prepare(self.r, self.cfg, role, context, secondary)
        except Blocked:
            record(action, "Denied", role=role, run=self.r["id"])
            raise
        withheld = prepared != context and role != "Security"
        context = prepared
        config = self.cfg
        if secondary:
            config = self.cfg.model_copy(
                deep=True, update=self.cfg.secondary.model_dump()
            )
            config.profiles[role].model = config.profiles[role].effort = ""
        with self.lock:
            task = self.node(name, parents, role)
            fingerprint = digest(json.dumps(context, sort_keys=True))
            if name in self.r["results"]:
                if task.get("contextDigest") != fingerprint:
                    raise Blocked(
                        "Evidence changed since the previous model call. Start a fresh audit."
                    )
                return policy.response(role, context, self.r["results"][name])
            task["contextDigest"] = fingerprint
            task.update(model=config.selection(role)[0], provider=config.provider)
        for attempt in range(1 + self.cfg.retries):
            with self.lock:
                self.check()
                reserve = reserved_calls(self.r, task, self.cfg.calls)
                if self.r["calls"] >= self.cfg.calls - reserve:
                    if task["state"] == "Paused":
                        raise Blocked(
                            "Increase the invocation budget to retry the paused task."
                        )
                    task["state"] = "Skipped"
                    self.limit(name + " skipped because the attempt limit was reached.")
                    self.event(name + " skipped · invocation budget reached")
                    return {}
                self.begin_task(task)
                task.update(
                    attempts=task.get("attempts", 0) + 1,
                    effort=config.selection(role)[1],
                )
                task["ranges"] = context.get("ranges", {})
                if "before" in context and "finding" in context:
                    window = context.get("after", context["before"])
                    task["ranges"] = {
                        context["finding"]["path"]: {
                            k: v for k, v in window.items() if k != "text"
                        }
                    }
                self.r["calls"] += 1
                if withheld:
                    record("filtered", "Withheld", role=role, run=self.r["id"])
                    self.event(role + " · withheld sensitive or instruction-like text")
                self.event(name + " started · " + task["model"])
            started = time.monotonic()
            try:
                record(
                    action,
                    "Started",
                    role=role,
                    provider=config.provider,
                    run=self.r["id"],
                )
                result, usage = self.runtime.invoke(
                    role,
                    context,
                    config,
                    lambda: (
                        self.cancel.is_set()
                        or self.halt.is_set()
                        or time.monotonic() - started >= self.cfg.timeout
                    ),
                )
                # Account for the response even if cancellation or validation rejects its content.
                with self.lock:
                    metrics = {
                        k: v
                        for k, v in usage.items()
                        if (
                            k
                            in ("input_tokens", "output_tokens", "cached_input_tokens")
                            and type(v) is int
                            and v >= 0
                        )
                        or (
                            k
                            in ("reportedModel", "identity", "cliVersion", "cliSource")
                            and isinstance(v, str)
                        )
                    }
                    self.r["usage"].append(
                        dict(
                            name=name,
                            model=task["model"],
                            provider=config.provider,
                            effort=task["effort"],
                            attempt=task["attempts"],
                            **metrics,
                        )
                    )
                self.check()
                result = policy.response(role, context, result)
                record(
                    action,
                    "Completed",
                    role=role,
                    provider=config.provider,
                    run=self.r["id"],
                )
                with self.lock:
                    result = sanitize(result)
                    self.r["results"][name] = result
                    task.update(
                        state="Completed",
                        seconds=round(task["seconds"] + time.monotonic() - started, 3),
                    )
                    self.event(name + " completed")
                return result
            except Exception as exc:
                record(
                    action,
                    "Cancelled" if self.cancel.is_set() else "Failed",
                    role=role,
                    provider=config.provider,
                    run=self.r["id"],
                )
                with self.lock:
                    task.update(
                        state="Paused",
                        seconds=round(task["seconds"] + time.monotonic() - started, 3),
                    )
                    self.check()
                    if isinstance(exc, Blocked) or attempt == self.cfg.retries:
                        self.halt.set()
                        if isinstance(exc, Blocked):
                            raise
                        raise Blocked(
                            name
                            + " failed or timed out. Check CLI access and remaining budget."
                        ) from exc
                    self.event(name + " retrying")

    def execute(self):
        r = self.r
        self.start = time.monotonic()
        self.elapsed = r["duration"]
        r.update(state="Running", error="", limitations=[], inconclusive=False)
        kind = "repair" if r.get("fix") else "run"
        self.db.activity.record(kind, "Started", run=r["id"])
        self.event("Audit started" if not r["tasks"] else "Audit resumed")
        try:
            self.pipeline()
            self.check()
            r["state"] = (
                "Inconclusive"
                if r.get("inconclusive")
                else "Partial"
                if r.get("limitations")
                else "Completed"
            )
            updates = ()
            if r["state"] == "Completed" and not r.get("fix") and not r["benchmark"]:
                # Publish the new report and retire obsolete proposals together.
                project = dict(self.db.get("project", r["project"]), id=r["project"])
                updates = tuple(issues.superseded(self.db, project, hashes=r["hashes"]))
            self.event(
                "Report ready"
                if r["state"] == "Completed"
                else r["state"] + " · " + r["limitations"][0],
                updates=updates,
            )
        except Exception as exc:
            aborted = self.cancel.is_set()
            r["state"] = "Cancelled" if aborted else "Paused"
            r["error"] = (
                ""
                if aborted
                else (
                    str(exc)
                    if isinstance(exc, (Blocked, ValueError))
                    and type(exc).__name__ != "ValidationError"
                    else "Task interrupted. Check the project, runtime and budget."
                )
            )
            for t in r["tasks"]:
                if t["state"] in ("Running", "Waiting") or (
                    aborted and t["state"] == "Paused"
                ):
                    t["state"] = r["state"]
            self.event(r["state"] + " " + r["error"])
        self.db.activity.record(kind, r["state"], run=r["id"])
        return r

    def pipeline(self):
        r = self.r
        project = (
            evaluation.fixture(r["project"])
            if r["benchmark"]
            else self.db.get("project", r["project"])
        )
        task = self.node("Inventory", [])
        self.begin_task(task)
        self.event("Indexing project files")
        if any(r.get(k) != project.get(k) for k in ("head", "localVersion")):
            raise Blocked("Working copy changed. Start a new audit.")
        if (
            project.get("github")
            and project.get("filtered")
            and project.get("parserVersion") != languages.VERSION
        ):
            raise Blocked("Reimport the GitHub URL to refresh file types and masking.")
        disk_hashes = {}
        files, hashes, summary = project_source(
            self.db, project, disk_hashes=disk_hashes
        )
        if r["benchmark"]:
            evaluation.pinned(r["project"], hashes)
        if r.get("sourceScope") and r["sourceScope"] != scope_id(hashes):
            raise Blocked(
                "Eligible files changed after preview. Reopen the audit and check the scope."
            )
        if r.get("diskHashes", disk_hashes) != disk_hashes:
            raise Blocked("Local files changed since pause. Start a new audit.")
        if disk_hashes:
            r["diskHashes"] = disk_hashes
        full = files
        index = (
            semantics.Project(full, summary.get("literalModules", ()))
            if r["mode"] != "Solo"
            else None
        )
        if r.get("revision") != project.get("revision"):
            raise Blocked("GitHub snapshot changed. Start a new audit.")
        if r["hashes"] and hashes != r["hashes"]:
            raise Blocked("Source changed since pause. Start a new audit.")
        if "baselineId" not in r:
            prev = None if r["benchmark"] else self.db.previous(r["project"], r["id"])
            r["baselineId"] = prev["id"] if prev else ""
        else:
            prev = self.db.get("run", r["baselineId"])

        def compatible(prior):
            if (
                prior["mode"] != r["mode"]
                or prior.get("javaCheck", False) != r.get("javaCheck", False)
                or prior.get("webCheck", "off") != r.get("webCheck", "off")
                or prior.get("checkVersion") != languages.VERSION
                or "coverage" not in prior
                or any("issueKey" not in f for f in prior["findings"])
            ):
                return False
            if r["mode"] == "Quick":
                return True
            return all(
                prior["settings"].get(k) == r["settings"].get(k)
                for k in ("profiles", "model", "provider", "effort", "secondary")
            )

        if (
            r["incremental"]
            and prev
            and not project_checks(r)
            and compatible(prev)
            and r.get("advisories", project.get("advisories", []))
            == prev.get("advisories", [])
        ):
            files = {
                k: v for k, v in files.items() if prev["hashes"].get(k) != hashes[k]
            }
            if index:
                changed = set(files) | (prev["hashes"].keys() - full.keys())
                callers = {
                    p: full[p]
                    for p, deps in index.dependencies.items()
                    if deps & changed and p not in files
                }
                files.update(callers)
                if callers:
                    self.event(
                        f"Rechecking {len(callers)} Python callers of changed modules"
                    )
        elif r["incremental"] and prev:
            self.event(
                "Review settings or imported evidence changed · rechecking all eligible files"
            )
        prior_imports = (prev or {}).get("checkedImports", {})
        r["checkedImports"] = {
            p: v for p, v in prior_imports.items() if p in full and p not in files
        }
        masked = summary.pop("maskedChecks", {})
        r["coverage"] = {
            p: (
                "Unchanged"
                if p not in files
                else "Indexed"
                if r["mode"] == "Solo"
                else languages.coverage(p)
            )
            for p in full
        }
        r.update(
            checkVersion=languages.VERSION,
            hashes=hashes,
            architecture={**summary, "inScope": len(files)},
        )
        if (
            r["incremental"]
            and prev
            and prev.get("limitations")
            and len(files) < len(full)
        ):
            self.limit(
                "The previous audit had incomplete checks. Run a full audit to recheck unchanged files."
            )
        self.finish_local(task)
        self.event(f"Indexed {len(full)} files · {len(files)} in scope")
        local = self.node("Local checks", ["Inventory"])
        r["findings"] = []
        r["generated"] = ""
        cached = 0
        if r["mode"] != "Solo":
            self.begin_task(local)
            self.event("Checking files locally")
            for path, src in files.items():
                self.check()
                key = digest(languages.VERSION + ":" + path + ":" + hashes[path])
                if (
                    "[REDACTED]" in src
                    and languages.parser_for(path)
                    and path not in masked
                ):
                    r["coverage"][path] = "Masking only · refresh this snapshot"
                    self.limit(
                        "Reimport this snapshot to check masked files with the new parsers."
                    )
                    key = digest("masked:" + key)
                items = None if r["benchmark"] else self.db.get("cache", key)
                if items is None:
                    items, ok = checked(path, src, masked)
                    if ok:
                        if not r["benchmark"]:
                            self.db.put("cache", key, items)
                    else:
                        r["coverage"][path] = languages.incomplete(items)
                        self.limit(
                            "Some local syntax checks did not finish. Check file coverage."
                        )
                else:
                    cached += 1
                # Dependency-dependent results never enter the single-file cache.
                items = items + index.check(path, prior_imports.get(path))
                if path in index.incomplete and path in prior_imports:
                    # A repeated audit of the same unsupported code is still
                    # incomplete. Keep the last verified baseline until recovery.
                    r["checkedImports"][path] = prior_imports[path]
                elif path in index.references:
                    r["checkedImports"][path] = index.references[path]
                if path in index.incomplete:
                    r["coverage"][path] = (
                        "Python checks incomplete · masked, unparsed or unresolved code"
                    )
                    # A parser finding completes the syntax check, even though no
                    # flow checks are possible. Never clear previous issues on this path.
                    if "[REDACTED]" in src or not any(
                        i["title"] == "Python syntax error" for i in items
                    ):
                        self.limit(
                            "Python analysis could not finish for some files. Check file coverage."
                        )
                if len(items) > 50 or len(items) + len(r["findings"]) > 200:
                    self.limit(
                        "Local observations truncated at 50 per file or 200 per audit."
                    )
                    r["truncated"] = True
                for item in items[:50]:
                    if len(r["findings"]) < 200:
                        merge(r["findings"], item)
            if not r["benchmark"]:
                if "advisories" not in r:
                    r["advisories"] = project.get("advisories", [])
                for item in r["advisories"]:
                    if (
                        item["path"] not in full
                        or item.get("sourceHash") != hashes[item["path"]]
                        or item.get("revision") != project.get("revision")
                    ):
                        self.limit(
                            "An imported report is stale. Reimport it for the current source."
                        )
                    elif item["path"] in files:
                        merge(r["findings"], item)
        r["findingTasks"] = {f["id"]: "Local checks" for f in r["findings"]}
        if r["mode"] == "Solo":
            local["state"] = "Skipped"
        else:
            self.finish_local(local)
        self.event(
            f"Local checks · {len(r['findings'])} observations · {cached} cached files"
        )
        last = ["Local checks"]
        if files and r["mode"] != "Quick":
            last = self.agents(files, prev, full)
        if (
            r["executeTests"]
            and not r["tests"]
            and (project_checks(r) or any(p.endswith(".py") for p in full))
        ):
            self.test("Baseline", full, last)
            last = ["Baseline"]
        if r["tests"] and project_checks(r):
            baseline = r["tests"][0]
            for path in baseline.get("checked", []):
                if path in r["coverage"]:
                    r["coverage"][path] += (
                        " + Java compiler"
                        if path.endswith(".java")
                        else " + TypeScript compiler"
                    )
            for d in baseline.get("diagnostics", []):
                if len(r["findings"]) >= 200:
                    self.limit("Compiler observations truncated. See the Tests tab.")
                    r["truncated"] = True
                    break
                java = d["path"].endswith(".java")
                compiler = "Java" if java else "TypeScript"
                code = d["code"] if java else f"TS{d['code']}"
                merge(
                    r["findings"],
                    dict(
                        path=d["path"],
                        line=d["line"],
                        title=f"{compiler} {code}",
                        severity="Medium",
                        role="QA",
                        origin=compiler + " compiler",
                        status="Needs review",
                        unreviewed=True,
                        evidence=f"The isolated compiler reported {code} at line {d['line']}.",
                        impact="The source may fail a type check or require different project declarations.",
                        fix=f"Check this diagnostic with your project's {compiler} configuration and dependencies.",
                        explanation=f"The line didn’t type-check with the bundled {compiler} settings.",
                    ),
                )
        for item in r["findings"]:
            if item["origin"] in ("Java compiler", "TypeScript compiler"):
                r["findingTasks"][item["id"]] = "Baseline"
        if r["tests"] and r["tests"][0]["state"] in ("Unavailable", "Inconclusive"):
            self.limit("Baseline lacks test evidence.", inconclusive=True)
        if r["executeTests"] and not r["tests"]:
            self.limit(
                "No supported Python test target was available.", inconclusive=True
            )
        if (
            r["mode"] == "Deep"
            and self.cfg.profiles["Remediation"].enabled
            and not r.get("limitations")
        ):
            eligible = [
                f
                for f in r["findings"]
                if f["status"] == "Verified" and f["role"] == "QA"
            ]
            sources, ranges = context_windows(files, "Remediation", eligible[:12])
            eligible = [i for i in eligible[:12] if visible(i, ranges)]
            eligible_paths = {f["path"] for f in eligible}
            sources = {p: s for p, s in sources.items() if p in eligible_paths}
            ranges = {p: s for p, s in ranges.items() if p in eligible_paths}
            if sources and eligible:
                out = self.invoke(
                    "Remediation",
                    "Remediation",
                    last,
                    {"findings": eligible, "files": sources, "ranges": ranges},
                )
                r["patches"] = patches(
                    eligible,
                    out.get("changes", []),
                    full,
                    summary.get("literalModules", ()),
                )
                last = ["Remediation"]
                if r["executeTests"] and not r["tests"]:
                    for p in r["patches"]:
                        p["state"] = "Rejected"
                if r["tests"]:
                    for i, p in enumerate(r["patches"]):
                        changed = {
                            **full,
                            p["path"]: files[p["path"]].replace(
                                p["before"], p["after"], 1
                            ),
                        }
                        name = f"Regression {i + 1}"
                        p["test"] = self.test(name, changed, ["Remediation"])
                        p["comparison"] = compare_tests(r["tests"][0], p["test"])
                        if p["comparison"] == "Inconclusive":
                            self.limit(
                                "The test cases for "
                                + name
                                + " could not be compared.",
                                inconclusive=True,
                            )
                        if p["comparison"] != "Passed":
                            p["state"] = "Rejected"
                        last.append(name)
        if r.get("limitations"):
            for patch in r["patches"]:
                if patch["state"] == "Pending":
                    patch["state"] = "Withheld"
        issues.identify(r, full)
        reconcile(r, prev)
        if r["benchmark"]:
            r["metrics"] = evaluation.score(r, files)
        self.node("Report", last)["state"] = "Completed"

    def test(self, name, files, last):
        java = self.r.get("javaCheck", False)
        web = self.r.get("webCheck", "off")
        if not self.r["executeTests"]:
            raise Blocked("Docker checks were not approved for this run.")
        generated = self.r["generated"] if self.r.get("generatedTests") is True else ""
        files = retained.inject(files, self.r.get("retained", []))
        evidence = digest(
            json.dumps(
                [
                    generated,
                    {
                        p: digest(s)
                        for p, s in files.items()
                        if p.endswith(".py")
                        or web != "off"
                        or (java and p.endswith(".java"))
                    },
                    *([web] if web != "off" else []),
                    *(["javac-21"] if java else []),
                ],
                sort_keys=True,
            )
        )
        for previous in self.r["tests"]:
            if previous["name"] == name:
                if previous.get("suiteDigest") != evidence:
                    raise Blocked("The test suite changed. Start a fresh audit.")
                if previous["state"] in ("Unavailable", "Inconclusive"):
                    self.limit(name + " lacks test evidence.", inconclusive=True)
                return previous
        t = self.node(name, last)
        self.begin_task(t)
        self.event(
            name
            + (
                " · isolated pytest"
                if not project_checks(self.r)
                else " · isolated project checks"
            )
        )
        start = time.monotonic()

        def stop():
            return self.cancel.is_set() or time.monotonic() - start > self.cfg.timeout

        def isolated(kind, code="", **options):
            record = self.db.activity.record
            record(kind, "Started", run=self.r["id"])
            try:
                result = run_tests(files, code, stop, **options)
            except Exception:
                record(
                    kind,
                    "Cancelled" if self.cancel.is_set() else "Failed",
                    run=self.r["id"],
                )
                raise
            record(kind, result["state"], run=self.r["id"])
            return result

        outputs = []
        if self.r.get("executePython", True):
            if self.r["generated"]:
                self.db.activity.record(
                    "generated",
                    "Allowed" if generated else "Withheld",
                    run=self.r["id"],
                )
            py = isolated("python", generated)
            outputs.append(retained.validate(py, self.r.get("retained", [])))
        if java:
            result = isolated("java", java=True)
            self.r.setdefault("tools", {}).update(result.get("versions", {}))
            outputs.append(result)
        if web != "off":
            result = isolated("web", web=web)
            self.r.setdefault("tools", {}).update(result.get("versions", {}))
            outputs.append(result)
        output = combined(outputs)
        if output["state"] in ("Unavailable", "Inconclusive"):
            self.limit(name + " lacks test evidence.", inconclusive=True)
        t.update(state=output["state"], seconds=round(time.monotonic() - start, 2))
        if (
            generated
            and self.r.get("executePython", True)
            and output["state"] in {"Passed", "Failed"}
        ):
            output["generatedDigest"] = digest(generated)
        self.r["tests"].append({"name": name, "suiteDigest": evidence, **output})
        self.event(name + " · " + output["state"])
        return output

    def agents(self, files, previous, full):
        r = self.r
        solo = r["mode"] == "Solo"
        allowed = [
            role
            for role in SPECIALISTS
            if self.cfg.profiles[role].enabled
            and (role != "Dependency" or r["architecture"]["manifests"])
            and (role != "Performance" or r["mode"] == "Deep" or len(files) > 10)
            and (
                role != "Security"
                or any(i["role"] == "Security" for i in r["findings"])
            )
        ]
        if solo:
            roles = ["QA"]
        elif allowed:
            context = dict(
                architecture=r["architecture"],
                paths=list(files)[:80],
                allowed=allowed,
                observations=[i["title"] for i in r["findings"][:15]],
                mode=r["mode"],
            )
            if previous and previous["hashes"] == r["hashes"]:
                context["previous"] = {
                    "strategy": previous["strategy"][:500],
                    "decisions": [p["state"] for p in previous["patches"]],
                }
            plan = self.invoke(
                "Orchestrator", "Orchestrator", ["Local checks"], context
            )
            r["strategy"] = plan.get("strategy", "")
            roles = [a for a in dict.fromkeys(plan.get("agents", [])) if a in allowed]
            reserve = 2 if self.cfg.secondary else int(self.cfg.calls >= 3)
            capacity = r.setdefault(
                "plannedCapacity", max(0, self.cfg.calls - r["calls"] - reserve)
            )
            if not roles:
                self.limit("No specialist review was performed.")
            if len(roles) > capacity:
                self.limit(
                    "Budget omitted planned specialists: "
                    + ", ".join(roles[capacity:])
                    + "."
                )
            roles = roles[:capacity]
        else:
            roles = []
            self.limit("No applicable specialists were enabled.")
        parents = (
            ["Inventory"] if solo else ["Orchestrator"] if allowed else ["Local checks"]
        )
        observations = r["findings"][:]

        windows = {}

        def specialist(role):
            issues = [i for i in observations if i["role"] == role][:20]
            snippets, ranges = context_windows(files, role, issues)
            windows[role] = ranges
            if not snippets and role != "Security":
                self.limit(role + " received no usable excerpts.")
                self.node(role, parents, role)["state"] = "Skipped"
                return {}
            ctx = dict(
                strategy=r["strategy"],
                observations=issues,
                files=snippets,
                ranges=ranges,
            )
            if solo:
                ctx["scope"] = (
                    "Single agent baseline. Include maintenance, dependency and redaction observations."
                )
            return self.invoke(role, role, parents, ctx)

        for role in roles:
            queued = self.node(role, parents, role)
            if (
                role not in r["results"]
                and queued["state"] == "Paused"
                and not queued.get("attempts")
            ):
                queued["state"] = "Waiting"
        with ThreadPoolExecutor(max_workers=self.cfg.parallel) as pool:
            futures = [pool.submit(specialist, role) for role in roles]
            errors = [f.exception() for f in futures if f.exception()]
            if errors:
                raise next((e for e in errors if isinstance(e, Blocked)), errors[0])
        for role, future in zip(roles, futures):
            self.collect(
                role,
                future.result(),
                files,
                windows[role],
            )
        if r["generated"] and not r.get("generatedTests"):
            self.event("Generated tests saved for review · execution withheld")
        last = roles or parents
        if r["executeTests"] and (
            project_checks(r) or any(p.endswith(".py") for p in full)
        ):
            self.test("Baseline", full, last)
            last = ["Baseline"]
        if r["findings"] and not solo:
            snippets, ranges = context_windows(
                files, "Verification", r["findings"][:24]
            )
            findings = [f for f in r["findings"][:24] if visible(f, ranges)]
            paths = {f["path"] for f in findings}
            snippets = {p: s for p, s in snippets.items() if p in paths}
            ranges = {p: s for p, s in ranges.items() if p in paths}
            evidence = [
                dict(
                    state=t["state"],
                    summary="Saved test logs withheld."
                    if r.get("retained")
                    else t["summary"][:1800],
                    counts=t.get("counts", {}),
                )
                for t in r["tests"]
                if t["name"] == "Baseline"
            ]
            ctx = dict(findings=findings, tests=evidence, files=snippets, ranges=ranges)
            votes = []
            for secondary in [False, True] if self.cfg.secondary else [False]:
                name = "Second opinion" if secondary else "Verification"
                result = (
                    self.invoke(
                        name,
                        "Verification",
                        last,
                        json.loads(json.dumps(ctx)),
                        secondary=secondary,
                    )
                    if findings
                    else {}
                )
                if findings:
                    last = [name]
                groups = {}
                for v in result.get("decisions", []):
                    groups.setdefault(v["id"], []).append(v)
                votes.append(
                    {
                        f["id"]: groups[f["id"]][0]
                        for f in findings
                        if len(groups.get(f["id"], [])) == 1
                    }
                )
            # Snapshot the *same* candidates before either verdict changes their status.
            # Both reviewers receive the original, independent request.
            pairs = []
            for candidate in r["findings"]:
                if candidate.get("unlocated"):
                    continue
                vid = candidate["id"]
                pairs.append(
                    dict(
                        path=candidate["path"],
                        line=candidate["line"],
                        primary=votes[0].get(vid, {}).get("decision"),
                        secondary=votes[1].get(vid, {}).get("decision")
                        if len(votes) > 1
                        else None,
                    )
                )
            matched = [p for p in pairs if p["primary"] and p["secondary"]]
            r["reviewStats"] = dict(
                candidates=len(pairs),
                reviewed=sum(bool(p["primary"]) for p in pairs),
                paired=len(matched),
                disagreements=sum(p["primary"] != p["secondary"] for p in matched),
                rejected=sum(p["primary"] == "reject" for p in pairs),
            )
            if r["benchmark"]:
                r["reviewTrace"] = pairs
            revisit = {}
            for f in r["findings"]:
                primary = votes[0].get(f["id"])
                second = votes[1].get(f["id"]) if len(votes) > 1 else None
                if primary:
                    f["review"] = primary["reason"][:700]
                if self.cfg.secondary:
                    f["secondReview"] = (
                        second["decision"] + " · " + second["reason"][:700]
                        if second
                        else "No unique second opinion. Review manually."
                    )
                if not primary or (self.cfg.secondary and not second):
                    f.update(status="Needs review", unreviewed=True)
                    self.limit(
                        "Some findings lack a unique verdict for the cited source range."
                    )
                elif second and primary["decision"] != second["decision"]:
                    f["status"] = "Needs review"
                elif primary["decision"] == "reject":
                    f["status"] = "Rejected"
                elif primary["decision"] == "revisit":
                    f["status"] = "Needs review"
                    if f["role"] in roles:
                        revisit.setdefault(f["role"], []).append(f)
                elif f["status"] == "Suspected":
                    f["status"] = "Supported"
            for role, items in revisit.items():
                name = role + " follow-up"
                snippets, ranges = context_windows(files, role, items)
                new = self.invoke(
                    name,
                    role,
                    ["Verification"],
                    dict(revisit=items, files=snippets, ranges=ranges),
                )
                count = len(r["findings"])
                self.collect(role, {**new, "pytest_code": ""}, files, ranges, name)
                for f in r["findings"][count:]:
                    f.update(status="Needs review", unreviewed=True)
                    self.limit("New follow-up findings have no independent review.")
                last.append(name)
        return last

    def collect(self, role, result, files, ranges, task_name=None):
        first = len(self.r["findings"])
        for finding in result.get("findings", [])[:4]:
            path = finding["path"]
            if (
                path not in files
                or (role != "Security" and not visible(finding, ranges))
                or not 1 <= finding["line"] <= len(files[path].splitlines())
                or not finding["evidence"].strip()
            ):
                continue
            if (
                role == "Security"
                and files[path].splitlines()[finding["line"] - 1] != "[REDACTED]"
            ):
                continue
            for prior in self.r["findings"]:
                if (
                    prior["status"] == "Needs review"
                    and prior["role"] == role
                    and prior["path"] == path
                    and prior["line"] == finding["line"]
                ):
                    prior["review"] = prior.get("review", "") + (
                        " Follow-up evidence (unverified): " + finding["evidence"][:500]
                    )
            merge(
                self.r["findings"],
                dict(
                    finding,
                    role=role,
                    status="Suspected",
                    origin="Codex"
                    if self.cfg.provider == "chatgpt"
                    else self.cfg.provider,
                ),
            )
        for item in self.r["findings"][first:]:
            self.r.setdefault("findingTasks", {})[item["id"]] = task_name or role
        code = result.get("pytest_code", "")
        if role not in ("QA", "Performance") or not code:
            return

        def discard(reason):
            self.db.activity.record(
                "generated", "Withheld", run=self.r["id"], role=role
            )
            message = role + " produced " + reason + ". It was withheld."
            if self.r.get("generatedTests"):
                self.limit(message, inconclusive=True)
            self.event(message)

        if len(code) > 6000 or "[REDACTED]" in code or policy.filtered(code) != code:
            discard("oversized, instruction-like or masked test code")
            return
        try:
            tree = ast.parse(code)
            names = [
                node.name
                for node in tree.body
                if isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                )
            ]
            prior = {
                getattr(node, "name", None)
                for node in ast.parse(self.r["generated"]).body
            }
            if len(set(names)) != len(names) or prior.intersection(names):
                discard("duplicate test definitions")
            else:
                self.r["generated"] += "\n" + code
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            discard("invalid test code")


def sanitize(value):
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize(v) for v in value[:30]]
    return redact(value)[:8000] if isinstance(value, str) else value
