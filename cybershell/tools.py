"""Isolated test runner and passive import adapter for Trivy JSON."""

import io
import json
import re
import subprocess
import tarfile
import tempfile
import threading
import time
import uuid

from . import docker_runtime, javac
from .dependencies import matches_dependency
from .installations import clean_env
from .snapshot import digest, redact


def trivy(data, files):
    findings = []
    for entry in data.get("Results", [])[:100]:
        path = entry.get("Target", "").replace("\\", "/")
        if path not in files:
            continue
        for v in (entry.get("Vulnerabilities") or [])[:50]:
            name = str(v.get("PkgName", ""))[:100]
            advisory = str(v.get("VulnerabilityID", ""))[:80]
            version = str(v.get("InstalledVersion", ""))[:64]
            level = str(v.get("Severity", "")).title()
            if (
                not name
                or not advisory
                or level not in ("Low", "Medium", "High", "Critical")
            ):
                continue
            matches = [
                n
                for n, s in enumerate(files[path].splitlines(), 1)
                if (
                    matches_dependency(s, name, version)
                    if path.split("/")[-1] == "requirements.txt"
                    else re.search(
                        r"(?<![\w.-])" + re.escape(name) + r"(?![\w.-])", s, re.I
                    )
                )
            ]
            located = len(matches) == 1
            line = matches[0] if located else 1
            findings.append(
                dict(
                    path=path,
                    line=line,
                    role="Dependency",
                    title=redact(f"{advisory} · {name}"),
                    severity=level,
                    status="Reported",
                    origin="Trivy import",
                    sourceHash=digest(files[path]),
                    unlocated=not located,
                    evidence=redact(f"Trivy reported {name} {version} in {path}."),
                    impact="Imported advisory. Check applicability against the installed build.",
                    fix=redact(
                        "Review upstream guidance. Reported fixed versions: "
                        + str(v.get("FixedVersion") or "unspecified")[:120]
                    ),
                )
            )
    return findings[:100]


MAX_OUTPUT = 1_048_576
WALL_SECONDS = 90


def _exchange(proc, payload, stop):
    """Drain both pipes concurrently. Never buffer more than one extra byte."""
    deadline = time.monotonic() + WALL_SECONDS
    output = []
    done = threading.Event()
    failed = threading.Event()

    def write():
        try:
            with proc.stdin as stream:
                stream.write(payload)
        except BrokenPipeError:
            # Docker can quit early when an image is absent.
            pass
        except OSError:
            failed.set()

    def read():
        try:
            with proc.stdout as stream:
                output.append(stream.read(MAX_OUTPUT + 1))
        except OSError:
            failed.set()
        finally:
            done.set()

    writer = threading.Thread(target=write, daemon=True)
    reader = threading.Thread(target=read, daemon=True)
    writer.start()
    reader.start()
    while True:
        if stop():
            raise InterruptedError("Test timeout or cancellation")
        if time.monotonic() >= deadline:
            raise TimeoutError("Docker exceeded the wall time limit.")
        if not done.wait(0.1):
            continue
        if failed.is_set() or not output:
            raise OSError("Docker communication failed.")
        if len(output[0]) > MAX_OUTPUT:
            raise OverflowError("Docker output exceeded 1 MiB.")
        if proc.poll() is not None and not writer.is_alive():
            return output[0]
        time.sleep(0.02)


def run_tests(files, generated, stop, *, web="off", java=False):
    isolated = java or web != "off"
    if isolated and generated or java and web != "off":
        raise ValueError("Use separate runner inputs.")
    image = docker_runtime.IMAGES[
        "javaDocker" if java else "webDocker" if isolated else "docker"
    ]
    try:
        prefix, _ = docker_runtime.local_command()
    except ValueError as exc:
        return {"state": "Unavailable", "summary": str(exc)}
    name = "cybershell-" + uuid.uuid4().hex
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        if java:
            sources = {p: s for p, s in files.items() if p.endswith(".java")}
            if not sources or any("[REDACTED]" in s for s in sources.values()):
                return dict(
                    state="Inconclusive",
                    summary="Java checks require unmasked Java files.",
                )
        elif web != "off":
            if web not in {"types", "tests", "both"}:
                raise ValueError("Unknown web check.")
            sources = {
                p: s for p, s in files.items() if re.search(r"\.[cm]?[jt]sx?$", p, re.I)
            }
            if not sources:
                return dict(
                    state="Inconclusive",
                    summary="No JavaScript or TypeScript files to check.",
                )
            if any("[REDACTED]" in s.splitlines() for s in sources.values()):
                return dict(
                    state="Inconclusive",
                    summary="Web checks need unmasked source. Review masked files or choose a smaller scope.",
                )
        else:
            sources = {p: s for p, s in files.items() if p.endswith(".py")}
        if generated:
            if "test_cybershell_generated.py" in sources:
                return dict(
                    state="Inconclusive",
                    summary="Generated test filename conflicts with a project test.",
                )
            sources["test_cybershell_generated.py"] = generated
        if len(sources) > 1013:
            return dict(state="Inconclusive", summary="Runner file count exceeded.")
        total = 0
        for path, source in sources.items():
            if not re.fullmatch(r"[\w ./@+-]{1,230}", path) or any(
                part in {"", ".", ".."} or part.startswith(".")
                for part in path.split("/")
            ):
                return dict(state="Inconclusive", summary="Invalid runner file path.")
            if "[REDACTED]" in source.splitlines() or redact(source) != source:
                return dict(
                    state="Inconclusive",
                    summary="Runner inputs contain masked or sensitive text.",
                )
            data = source.encode()
            total += len(data)
            if len(data) > 200_000 or total > 8_388_608:
                return dict(
                    state="Inconclusive", summary="Runner input exceeds the size limit."
                )
            info = tarfile.TarInfo(path)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    cmd = [
        *prefix,
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--memory=640m" if isolated else "--memory=384m",
        "--memory-swap=640m" if isolated else "--memory-swap=384m",
        "--cpus=1",
        "--ulimit",
        "nofile=512:512",
        "--pids-limit=64",
        "--ulimit",
        "fsize=1048576:1048576",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=48m",
        image,
        *([web] if web != "off" else []),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in clean_env().items() if k.upper() != "CODEX_HOME"}
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=tmp,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return dict(
                state="Unavailable", summary="Unable to start the Docker client."
            )
        finished = False
        try:
            if stop():
                raise InterruptedError("Test timeout or cancellation")
            output = _exchange(proc, archive.getvalue(), stop)
            finished = True
        except InterruptedError:
            raise
        except (OverflowError, TimeoutError) as exc:
            return dict(state="Inconclusive", summary=str(exc))
        except OSError:
            return dict(state="Inconclusive", summary="Docker communication failed.")
        finally:
            if not finished:
                try:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=5)
                finally:
                    subprocess.run(
                        [*prefix, "rm", "-f", name],
                        env=env,
                        cwd=tmp,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10,
                    )
    if isolated:
        if proc.returncode == 125:
            return dict(
                state="Unavailable",
                summary=f"Build the {image} Docker image first.",
            )
        if java:
            return javac.result(output, proc.returncode, sources)
        return web_result(output, proc.returncode, web, sources)
    if proc.returncode == 125:
        return {
            "state": "Unavailable",
            "summary": "Check Docker and build cybershell-py:2 locally.",
        }
    return parse_tests(output, proc.returncode, bool(generated))


def parse_tests(output, exit_code, generated=False):
    log, _, payload = (
        output.decode(errors="replace")
        .replace("\r\n", "\n")
        .rpartition("\nCYBERSHELL_CASES\n")
    )
    summary = redact(log[-1800:])
    try:
        items = json.loads(payload)
        if (
            not isinstance(items, dict)
            or not 1 <= len(items) <= 500
            or exit_code not in (0, 1)
        ):
            raise ValueError()
        cases = {}
        counts = {}
        for node, outcome in items.items():
            if len(node) > 300 or outcome not in ("passed", "failed", "skipped"):
                raise ValueError()
            # Keep parameter values out of the evidence and reviewer prompt.
            label = redact(node.split("[")[0])
            cases[digest(node)] = {"name": label, "outcome": outcome}
            if node.startswith(
                ("test_cybershell_saved_", "test_cybershell_generated.py::")
            ):
                cases[digest(node)]["caseKey"] = digest(node.partition("::")[2])
            counts[outcome] = counts.get(outcome, 0) + 1
        if bool(exit_code) != bool(counts.get("failed")) or not (
            counts.get("passed") or counts.get("failed")
        ):
            raise ValueError()
        generated_cases = [
            status
            for node, status in items.items()
            if node.startswith("test_cybershell_generated.py::")
        ]
        if generated and (not generated_cases or "skipped" in generated_cases):
            raise ValueError()
        return dict(
            state="Failed" if exit_code else "Passed",
            summary=summary,
            cases=cases,
            counts=counts,
        )
    except (TypeError, ValueError, RecursionError):
        return dict(
            state="Inconclusive",
            summary="Missing or incomplete pytest case evidence. " + summary,
        )


def compare_tests(base, after, prior=None):
    """Only a comparable suite may clear an edit. A missing failure is not a pass."""
    if after["state"] == "Failed":
        return "Failed"
    if after["state"] != "Passed" or base["state"] not in ("Passed", "Failed"):
        return "Inconclusive"
    before = base.get("cases", {})
    current = after.get("cases", {})
    if not before or before.keys() != current.keys():
        return "Inconclusive"
    if prior and prior["state"] in ("Passed", "Failed"):
        previous = prior.get("cases", {})
        if previous.keys() != before.keys() or any(
            before[k]["outcome"] != v["outcome"] for k, v in previous.items()
        ):
            return "Inconclusive"
    for key, case in before.items():
        if case["outcome"] != "skipped" and current[key]["outcome"] != "passed":
            return "Inconclusive"
    return "Passed"


def web_result(output, code, mode, files):
    """Reject incomplete suites. Return diagnostic codes, never project text."""
    try:
        if code or len(output) > 400000:
            raise ValueError()
        data = json.loads(output)
        versions = {k: data[k] for k in ("typescript", "node")}
        if not all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in versions.values()):
            raise ValueError()
        cases = data["cases"]
        if not isinstance(cases, dict) or not 1 <= len(cases) <= 500:
            raise ValueError()
        if mode in {"types", "both"} and "TypeScript compiler" not in cases:
            raise ValueError()
        if mode in {"tests", "both"} and not any(
            k.startswith("Node · ") and v != "skipped" for k, v in cases.items()
        ):
            raise ValueError()
        if not isinstance(data["checked"], list) or any(
            path not in files for path in data["checked"]
        ):
            raise ValueError()
        if mode in {"types", "both"} and not data["checked"]:
            raise ValueError()
        bad = "failed" in cases.values()
        parsed = parse_tests(
            b"\nCYBERSHELL_CASES\n" + json.dumps(cases).encode(), int(bad)
        )
        diagnostics = data["diagnostics"]
        if not isinstance(diagnostics, list) or len(diagnostics) > 50:
            raise ValueError()
        notes = [
            f"TypeScript {versions['typescript']} · Node {versions['node']} · {len(data['checked'])} compiler inputs"
        ]
        for d in diagnostics:
            if (
                set(d) != {"path", "code", "line"}
                or d["path"] not in files
                or not isinstance(d["code"], int)
                or not 1 <= d["line"] <= files[d["path"]].count("\n") + 1
            ):
                raise ValueError()
            notes.append(f"{d['path']}:{d['line']} · TS{d['code']}")
        if data["complete"] is not True or parsed["state"] == "Inconclusive":
            parsed["state"] = "Inconclusive"
            notes.append(
                "Missing declarations, incomplete cases or unsupported project setup. Review with the project toolchain."
            )
        parsed.update(
            summary="\n".join(notes),
            versions=versions,
            diagnostics=diagnostics,
            checked=data["checked"],
        )
        return parsed
    except (AttributeError, KeyError, ValueError, TypeError, RecursionError):
        return dict(
            state="Inconclusive",
            summary="No complete web evidence. Check the image, TypeScript inputs and node:test files.",
        )


def combined(outputs):
    if len(outputs) == 1:
        return outputs[0]
    if not outputs:
        return dict(state="Inconclusive", summary="No selected test suite.")
    states = [t["state"] for t in outputs]
    state = (
        "Inconclusive"
        if any(s not in ("Passed", "Failed") for s in states)
        else "Failed"
        if "Failed" in states
        else "Passed"
    )
    cases = {k: v for t in outputs for k, v in t.get("cases", {}).items()}
    if sum(len(t.get("cases", {})) for t in outputs) != len(cases):
        state = "Inconclusive"
    return dict(
        versions={k: v for t in outputs for k, v in t.get("versions", {}).items()},
        diagnostics=[d for t in outputs for d in t.get("diagnostics", [])],
        checked=[p for t in outputs for p in t.get("checked", [])],
        state=state,
        cases=cases,
        summary="\n".join(t["summary"] for t in outputs),
    )
