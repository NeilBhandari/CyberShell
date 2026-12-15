"""Isolated test runner and passive import adapter for Trivy JSON."""

import io
import re
import shutil
import subprocess
import tarfile
import tempfile
import uuid

from .snapshot import redact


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
            line = next(
                (n for n, s in enumerate(files[path].splitlines(), 1) if name in s), 1
            )
            findings.append(
                dict(
                    path=path,
                    line=line,
                    role="Dependency",
                    title=redact(f"{advisory} · {name}"),
                    severity=level,
                    status="Reported",
                    origin="Trivy import",
                    evidence=redact(f"Trivy reported {name} {version} in {path}."),
                    impact="Imported advisory. Check applicability against the installed build.",
                    fix=redact(
                        "Review upstream guidance. Reported fixed versions: "
                        + str(v.get("FixedVersion") or "unspecified")[:120]
                    ),
                )
            )
    return findings[:100]


def run_tests(files, generated, stop):
    if not shutil.which("docker"):
        return {"state": "Unavailable", "summary": "Docker is not installed."}
    name = "cybershell-" + uuid.uuid4().hex
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        sources = {p: s for p, s in files.items() if p.endswith(".py")}
        if generated:
            sources["test_cybershell_generated.py"] = generated
        for path, source in sources.items():
            data = source.encode()
            info = tarfile.TarInfo(path)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    cmd = [
        "docker",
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
        "--memory=384m",
        "--cpus=1",
        "--pids-limit=64",
        "--ulimit",
        "fsize=1048576:1048576",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=48m",
        "cybershell-py:1",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen(
            cmd,
            cwd=tmp,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            payload = archive.getvalue()
            while True:
                if stop():
                    raise InterruptedError("Test timeout or cancellation")
                try:
                    output, _ = proc.communicate(payload, timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    payload = None
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
                subprocess.run(
                    ["docker", "rm", "-f", name],
                    cwd=tmp,
                    capture_output=True,
                    timeout=10,
                )
    if proc.returncode == 125:
        return {
            "state": "Unavailable",
            "summary": "Check Docker and build cybershell-py:1 locally.",
        }
    output = output.decode(errors="replace")
    counts = {
        label: int(num)
        for num, label in re.findall(r"(\d+) (passed|failed|skipped|errors?)", output)
    }
    return dict(
        state="Passed" if proc.returncode == 0 and counts.get("passed") else "Failed",
        summary=redact(output[-1800:]),
        counts=counts,
    )
