"""Explicit staged dependency graph. Completed nodes survive restarts and usage pauses."""

import ast
import difflib
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .models import ROOT, SAMPLE, SPECIALISTS, Audit, Settings
from .runtime import Blocked, Codex
from .snapshot import analyze, context_files, digest, project_source, redact
from .tools import run_tests


def identifier():
    return uuid.uuid4().hex[:12]


def create(store, req: Audit, *, persist=True):
    project = store.get("project", req.project)
    if not project:
        raise ValueError("Choose a repository.")
    if req.benchmark and (
        Path(project["path"]) != SAMPLE
        or req.mode == "Deep"
        or req.incremental
        or req.tests
    ):
        raise ValueError("Benchmarks use the unchanged sample and fixed settings.")
    if req.mode != "Quick" and not req.consent:
        raise ValueError("Confirm sending bounded context to Codex.")
    config = Settings() if req.benchmark else store.settings()
    if req.calls and not req.benchmark:
        config.calls = req.calls
    if req.mode == "Solo":
        config.calls = 1
    run = dict(
        **{**req.model_dump(exclude={"tests"}), "calls": 0},
        id=identifier(),
        name=project["name"],
        head=None if req.benchmark else project.get("head"),
        revision=project.get("revision"),
        started=time.time(),
        executeTests=req.tests,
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


def merge(findings, item):
    key = digest(f"{item['path']}:{item['line']}:{item['title']}")[:10]
    if any(
        i["id"] == key
        or (
            i["path"] == item["path"]
            and i["line"] == item["line"]
            and i["role"] == item["role"]
            and item["origin"] != "Trivy import"
            and i["origin"] != "Trivy import"
        )
        for i in findings
    ):
        return
    findings.append(dict(item, id=key))


def patches(findings, changes, files):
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
        if not f or any(c["id"] == f["id"] for c in results):
            continue
        path = f["path"]
        source = files.get(path, "")
        old, new = change["original"], change["replacement"]
        if (
            not old
            or old == new
            or source.count(old) != 1
            or len(old) + len(new) > 5000
            or redact(new) != new
        ):
            continue
        start = source[: source.index(old)].count("\n") + 1
        if not start <= f["line"] <= start + old.count("\n"):
            continue
        after = source.replace(old, new, 1)
        try:
            if path.endswith(".py"):
                ast.parse(after)
            if path.endswith(".json"):
                json.loads(after)
            if any(i["title"] == f["title"] for i in analyze(path, after)):
                continue
        except (SyntaxError, ValueError, RecursionError):
            continue
        diff = "".join(
            difflib.unified_diff(
                source.splitlines(True),
                after.splitlines(True),
                "a/" + path,
                "b/" + path,
            )
        )
        results.append(
            dict(
                id=f["id"],
                path=path,
                before=old,
                after=new,
                diff=diff,
                rationale=redact(change["rationale"])[:1200],
                state="Pending",
                test=None,
            )
        )
    return results


def score(run, files):
    labels = json.loads((ROOT / "benchmarks/labels.json").read_text())
    target = {(p, n) for p, lines in labels.items() for n in lines}
    predicted = {
        (i["path"], i["line"]) for i in run["findings"] if i["status"] != "Rejected"
    }
    tp = len(target & predicted)
    fp = len(predicted - target)
    n = sum(len(s.splitlines()) for s in files.values())
    return {
        "precision": tp / len(predicted) if predicted else None,
        "recall": tp / len(target),
        "falsePositive": fp / (n - len(target)) if n > len(target) else None,
        "hits": tp,
        "false": fp,
        "targets": len(target),
    }


class Engine:
    def __init__(self, db, run, cancel=None, runtime=None):
        self.db, self.r = db, run
        self.cancel = cancel or threading.Event()
        self.runtime = runtime or Codex(db)
        self.cfg = Settings.model_validate(run["settings"])
        self.lock = threading.RLock()
        self.halt = threading.Event()

    def event(self, message):
        with self.lock:
            self.r["events"].append({"at": time.time(), "message": message})
            self.r["duration"] = round(self.elapsed + time.monotonic() - self.start, 3)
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

    def invoke(self, name, role, parents, context, secondary=False):
        config = self.cfg
        if secondary:
            config = self.cfg.model_copy(
                deep=True, update=self.cfg.secondary.model_dump()
            )
            config.profiles[role].model = config.profiles[role].effort = ""
        with self.lock:
            if name in self.r["results"]:
                return self.r["results"][name]
            task = self.node(name, parents, role)
            task.update(model=config.selection(role)[0], provider=config.provider)
        for attempt in range(1 + self.cfg.retries):
            with self.lock:
                self.check()
                if self.r["calls"] >= self.cfg.calls:
                    if task["state"] == "Paused":
                        raise Blocked(
                            "Increase the invocation budget to retry the paused task."
                        )
                    task["state"] = "Skipped"
                    self.event(name + " skipped · invocation budget reached")
                    return {}
                task["state"] = "Running"
                self.r["calls"] += 1
                self.event(name + " started · " + task["model"])
            started = time.monotonic()
            try:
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
                self.check()
                with self.lock:
                    self.r["usage"].append(
                        {
                            "name": name,
                            "model": task["model"],
                            "provider": config.provider,
                            **usage,
                        }
                    )
                    result = sanitize(result)
                    self.r["results"][name] = result
                    task.update(
                        state="Completed", seconds=round(time.monotonic() - started, 2)
                    )
                    self.event(name + " completed")
                return result
            except Exception as exc:
                with self.lock:
                    task.update(
                        state="Paused", seconds=round(time.monotonic() - started, 2)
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
        r.update(state="Running", error="")
        self.event("Audit started" if not r["tasks"] else "Audit resumed")
        try:
            self.pipeline()
            self.check()
            r["state"] = "Completed"
            self.event("Report ready")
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
                if t["state"] in ("Running", "Waiting"):
                    t["state"] = r["state"]
            self.event(r["state"] + " " + r["error"])
        return r

    def pipeline(self):
        r = self.r
        project = self.db.get("project", r["project"])
        task = self.node("Inventory", [])
        if r["benchmark"]:
            project.pop("head", None)
        if r.get("head") != project.get("head"):
            raise Blocked("Working copy changed. Start a new audit.")
        disk_hashes = {}
        files, hashes, summary = project_source(
            self.db, project, disk_hashes=disk_hashes
        )
        if r.get("diskHashes", disk_hashes) != disk_hashes:
            raise Blocked("Local files changed since pause. Start a new audit.")
        if disk_hashes:
            r["diskHashes"] = disk_hashes
        full = files
        if r.get("revision") != project.get("revision"):
            raise Blocked("GitHub snapshot changed. Start a new audit.")
        if r["hashes"] and hashes != r["hashes"]:
            raise Blocked("Source changed since pause. Start a new audit.")
        if "baselineId" not in r:
            prev = None if r["benchmark"] else self.db.previous(r["project"], r["id"])
            r["baselineId"] = prev["id"] if prev else ""
        else:
            prev = self.db.get("run", r["baselineId"])
        if r["incremental"] and prev:
            files = {
                k: v for k, v in files.items() if prev["hashes"].get(k) != hashes[k]
            }
        r.update(hashes=hashes, architecture={**summary, "inScope": len(files)})
        task["state"] = "Completed"
        self.event(f"Indexed {len(files)} files in scope")
        local = self.node("Local checks", ["Inventory"])
        r["findings"] = []
        cached = 0
        if r["mode"] != "Solo":
            for path, src in files.items():
                self.check()
                key = digest("v1:" + path + ":" + hashes[path])
                items = self.db.get("cache", key)
                if items is None:
                    items = analyze(path, src)
                    self.db.put("cache", key, items)
                else:
                    cached += 1
                for item in items:
                    if len(r["findings"]) < 200:
                        merge(r["findings"], item)
            if not r["benchmark"]:
                if "advisories" not in r:
                    r["advisories"] = project.get("advisories", [])
                for item in r["advisories"]:
                    if item["path"] in files:
                        merge(r["findings"], item)
        local["state"] = "Skipped" if r["mode"] == "Solo" else "Completed"
        self.event(
            f"Local checks · {len(r['findings'])} observations · {cached} cached files"
        )
        last = ["Local checks"]
        if files and r["mode"] != "Quick":
            last = self.agents(files, prev)
        if r["executeTests"] and files and any(p.endswith(".py") for p in files):
            self.test("Baseline", full, last)
            last = ["Baseline"]
        if r["mode"] == "Deep" and self.cfg.profiles["Remediation"].enabled:
            eligible = [
                f
                for f in r["findings"]
                if f["status"] == "Verified" and f["role"] == "QA"
            ]
            sources = context_files(files, "Remediation", eligible)
            if sources:
                out = self.invoke(
                    "Remediation",
                    "Remediation",
                    last,
                    {"findings": eligible[:12], "files": sources},
                )
                r["patches"] = patches(
                    eligible, out.get("changes", []), {p: full[p] for p in sources}
                )
                last = ["Remediation"]
                if r["tests"] and r["tests"][0]["state"] != "Unavailable":
                    for i, p in enumerate(r["patches"]):
                        changed = {
                            **full,
                            p["path"]: files[p["path"]].replace(
                                p["before"], p["after"], 1
                            ),
                        }
                        name = f"Regression {i + 1}"
                        p["test"] = self.test(name, changed, ["Remediation"])
                        if p["test"]["state"] != "Passed":
                            p["state"] = "Rejected"
                        last.append(name)
        if r["benchmark"]:
            r["metrics"] = score(r, files)
        self.node("Report", last)["state"] = "Completed"

    def test(self, name, files, last):
        for previous in self.r["tests"]:
            if previous["name"] == name:
                return previous
        t = self.node(name, last)
        t["state"] = "Running"
        self.event(name + " · isolated pytest")
        start = time.monotonic()
        output = run_tests(
            files,
            self.r["generated"],
            lambda: self.cancel.is_set() or time.monotonic() - start > self.cfg.timeout,
        )
        t.update(state=output["state"], seconds=round(time.monotonic() - start, 2))
        self.r["tests"].append({"name": name, **output})
        self.event(name + " · " + output["state"])
        return output

    def agents(self, files, previous):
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
            if previous:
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
            roles = roles[: max(0, self.cfg.calls - 1 - reserve)]
        else:
            return ["Local checks"]
        parents = ["Inventory"] if solo else ["Orchestrator"]
        observations = r["findings"][:]

        def specialist(role):
            issues = [i for i in observations if i["role"] == role][:20]
            ctx = dict(
                strategy=r["strategy"],
                observations=issues,
                files=context_files(files, role, issues),
            )
            if solo:
                ctx["scope"] = (
                    "Single agent baseline. Include maintenance, dependency and redaction observations."
                )
            return self.invoke(role, role, parents, ctx)

        with ThreadPoolExecutor(max_workers=self.cfg.parallel) as pool:
            futures = [pool.submit(specialist, role) for role in roles]
            errors = [f.exception() for f in futures if f.exception()]
            if errors:
                raise next((e for e in errors if isinstance(e, Blocked)), errors[0])
        for role, future in zip(roles, futures):
            self.collect(
                role,
                future.result(),
                context_files(
                    files, role, [i for i in observations if i["role"] == role][:20]
                )
                if role != "Security"
                else files,
            )
        last = roles or parents
        if r["findings"] and not solo:
            findings = r["findings"][:24]
            second_context = (
                json.loads(
                    json.dumps(
                        dict(
                            findings=findings,
                            files=context_files(files, "Verification", findings),
                        )
                    )
                )
                if self.cfg.secondary
                else None
            )
            result = self.invoke(
                "Verification",
                "Verification",
                last,
                dict(
                    findings=findings,
                    files=context_files(files, "Verification", findings),
                ),
            )
            last = ["Verification"]
            revisit = {}
            for verdict in result.get("decisions", [])[:24]:
                item = next((f for f in findings if f["id"] == verdict["id"]), None)
                if not item:
                    continue
                item["review"] = verdict["reason"][:700]
                decision = verdict["decision"]
                if decision == "reject":
                    item["status"] = "Rejected"
                elif decision == "revisit":
                    item["status"] = "Needs review"
                    if item["role"] in roles:
                        revisit.setdefault(item["role"], []).append(item)
                elif item["status"] == "Suspected":
                    item["status"] = "Supported"
            if second_context:
                second = self.invoke(
                    "Second opinion",
                    "Verification",
                    last,
                    second_context,
                    secondary=True,
                )
                if not second:
                    raise Blocked("Increase the budget to run the secondary reviewer.")
                last = ["Second opinion"]
                primary = {v["id"]: v["decision"] for v in result.get("decisions", [])}
                for verdict in second.get("decisions", []):
                    item = next((f for f in findings if f["id"] == verdict["id"]), None)
                    if item:
                        item["secondReview"] = (
                            verdict["decision"] + " · " + verdict["reason"][:700]
                        )
                        if primary.get(item["id"]) != verdict["decision"]:
                            item["status"] = "Needs review"
                for item in r["findings"]:
                    if (
                        sum(v["id"] == item["id"] for v in second.get("decisions", []))
                        != 1
                    ):
                        item.update(
                            status="Needs review",
                            secondReview="No unique second opinion. Review manually.",
                        )
            for role, items in revisit.items():
                name = role + " follow-up"
                new = self.invoke(
                    name,
                    role,
                    ["Verification"],
                    dict(revisit=items, files=context_files(files, role, items)),
                )
                self.collect(
                    role,
                    new,
                    context_files(files, role, items) if role != "Security" else files,
                )
                last.append(name)
        return last

    def collect(self, role, result, files):
        for finding in result.get("findings", [])[:4]:
            path = finding["path"]
            if (
                path not in files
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
                    prior["review"] += (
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
        code = result.get("pytest_code", "")
        if role in ("QA", "Performance") and code and len(code) < 6000:
            try:
                ast.parse(code)
                if code not in self.r["generated"]:
                    self.r["generated"] += "\n" + code
            except SyntaxError:
                self.event(role + " generated invalid Python · discarded")


def sanitize(value):
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize(v) for v in value[:30]]
    return redact(value)[:8000] if isinstance(value, str) else value
