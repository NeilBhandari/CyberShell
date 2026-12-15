"""Bounded read-only ingestion. Never import modules, evaluate manifests or run Git in the target."""

import ast
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path

SKIP = {
    "node_modules",
    "vendor",
    "venv",
    "dist",
    "build",
    "target",
    "__pycache__",
    "coverage",
    "out",
    "env",
    "site-packages",
}
TYPES = {
    ".html": "HTML",
    ".css": "CSS",
    ".md": "Markdown",
    ".mjs": "JavaScript",
    ".vue": "Vue",
    ".sh": "Shell",
    ".py": "Python",
    ".tsx": "TypeScript",
    ".ts": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".cs": "C#",
    ".rb": "Ruby",
    ".json": "JSON",
    ".toml": "TOML",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".cpp": "C++",
    ".c": "C",
    ".php": "PHP",
    ".swift": "Swift",
    ".kt": "Kotlin",
}
MANIFESTS = {
    "requirements.txt",
    "pyproject.toml",
    "package.json",
    "go.mod",
    "Cargo.toml",
    "package-lock.json",
}
SECRET = re.compile(
    r"""(?i)(?:\b[\w-]*(?:secret|password|api[_-]?key|token|private[_-]?key|credential)[\w-]*["']?\s*[:=]\s*["']?[^\s"',;]{4,}|(?:sk-|gh[pousr]_|github_pat_|AKIA)[A-Za-z0-9_-]{10,}|Bearer\s+\S+|://[^/\s]+:[^/\s]+@)"""
)


def redact(text):
    return "\n".join(
        "[REDACTED]" if SECRET.search(line) else line for line in text.split("\n")
    )


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def repository(raw):
    if raw.startswith(("//", "\\\\")) or "://" in raw:
        raise ValueError("Use a local project directory.")
    path = Path(raw)
    if not path.is_absolute() or any(linked(p) for p in (path, *path.parents)):
        raise ValueError("Use an absolute directory without links or junctions.")
    path = path.resolve(strict=True)
    if (
        not path.is_dir()
        or path == Path.home()
        or path.parent == path
        or any(
            p.name.lower() in {".codex", ".ssh", ".aws", ".git"}
            for p in (path, *path.parents)
        )
    ):
        raise ValueError("Select a project folder, not a private or system directory.")
    return path


def project_source(store, project, *, disk_hashes=None, historical=False):
    if project.get("pendingLocal"):
        raise ValueError("Recover the interrupted local write in Repositories first.")
    if project.get("github"):
        data = store.get("archive", project["archive"])
        if not data:
            raise ValueError("Snapshot unavailable. Re-import this GitHub URL.")
        files, hashes, summary = data
    else:
        files, hashes, summary = snapshot(
            repository(project["path"]), disk_hashes=disk_hashes
        )
    if project.get("head"):
        for path, edit in store.get("copy", project["head"]).items():
            if hashes.get(path) != digest(edit["base"]):
                if historical and not project.get("github"):
                    continue
                raise ValueError(
                    "Original file changed. Export your patch and reconcile it in a clean checkout."
                )
            files[path] = edit["text"]
            hashes[path] = digest(edit["text"])
    return files, hashes, summary


def snapshot(root, *, disk_hashes=None):
    def entries():
        seen = 0
        for folder, dirs, names in os.walk(root, followlinks=False):
            base = Path(folder)
            dirs[:] = sorted(
                d
                for d in dirs
                if d.lower() not in SKIP
                and not d.startswith(".")
                and not linked(base / d)
            )
            seen += len(names) + len(dirs)
            if seen > 20000:
                raise ValueError("Too many files. Select a smaller subdirectory.")
            for name in sorted(names):
                p = base / name
                if not linked(p) and p.is_file():
                    yield p.relative_to(root).as_posix(), lambda path=p: path.open("rb")

    return scan_entries(entries(), disk_hashes=disk_hashes)


def scan_entries(entries, *, disk_hashes=None):
    files, hashes = {}, {}
    total = skipped = 0
    for rel, open_stream in entries:
        p = Path(rel)
        name = p.name
        if (
            any(d.startswith(".") or d.lower() in SKIP for d in rel.split("/")[:-1])
            or name.startswith(".")
            or name in {"labels.json", "comparison.json"}
            or (name not in MANIFESTS and p.suffix.lower() not in TYPES)
            or not re.fullmatch(r"[\w ./@+-]{1,230}", rel)
            or re.search(
                r"(?i)(secrets?|credentials?|auth\.json|private.key|service.account)",
                name,
            )
        ):
            skipped += 1
            continue
        with open_stream() as stream:
            raw = stream.read(200001)
        if len(raw) > 200000 or b"\0" in raw or b"PRIVATE KEY-----" in raw:
            skipped += 1
            continue
        total += len(raw)
        if len(files) >= 1000 or total > 8_000_000:
            raise ValueError("Source limit reached. Choose a smaller repository.")
        text = raw.decode("utf8", errors="replace").replace("\r\n", "\n")
        if disk_hashes is not None:
            disk_hashes[rel] = hashlib.sha256(raw).hexdigest()
        hashes[rel] = digest(text)
        files[rel] = redact(text)
    if not files:
        raise ValueError("No supported source files in this directory.")
    summary = {
        "files": len(files),
        "skipped": skipped,
        "languages": dict(
            Counter(TYPES.get(Path(p).suffix, "Manifest") for p in files).most_common()
        ),
        "manifests": [p for p in files if Path(p).name in MANIFESTS][:40],
        "entrypoints": [
            p
            for p in files
            if Path(p).stem
            in {"app", "main", "server", "index", "cli", "manage", "__main__"}
        ][:30],
        "tests": sum("test" in p.lower() for p in files),
    }
    return files, hashes, summary


def analyze(path, source):
    issues = []

    def add(line, title, role, level, evidence, impact, fix):
        issues.append(
            dict(
                path=path,
                line=line,
                title=title,
                role=role,
                severity=level,
                evidence=evidence,
                impact=impact,
                fix=fix,
                origin="Local checks",
                status="Verified",
            )
        )

    lines = source.splitlines()
    for n, line in enumerate(lines, 1):
        if line == "[REDACTED]":
            add(
                n,
                "Sensitive-looking assignment redacted",
                "Security",
                "Medium",
                "The redaction filter masked this line.",
                "A value matched a protection rule. Its validity is unknown.",
                "Check the original locally. Keep live credentials outside source control.",
            )
    if path.endswith(".py") and "[REDACTED]" not in source:
        try:
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for default in node.args.defaults + node.args.kw_defaults:
                        if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                            add(
                                default.lineno,
                                "Mutable default argument",
                                "QA",
                                "Medium",
                                f"{node.name} uses a mutable literal as a parameter default.",
                                "Calls share a default object and may retain previous data.",
                                "Accept None and create a fresh object inside the function.",
                            )
                if isinstance(node, ast.Dict):
                    keys = set()
                    for key in node.keys:
                        if isinstance(key, ast.Constant):
                            if key.value in keys:
                                add(
                                    key.lineno,
                                    "Duplicate dictionary key",
                                    "QA",
                                    "High",
                                    "A literal key occurs twice in one dictionary.",
                                    "The later entry overwrites the earlier value.",
                                    "Keep one entry for each intended key.",
                                )
                            keys.add(key.value)
        except SyntaxError as exc:
            add(
                exc.lineno or 1,
                "Python syntax error",
                "QA",
                "High",
                exc.msg,
                "The file cannot be parsed by this Python version.",
                "Correct the syntax and rerun tests.",
            )
        except (ValueError, RecursionError, OverflowError):
            raise ValueError("Source too complex to parse safely.")
    if Path(path).name == "requirements.txt":
        for n, line in enumerate(lines, 1):
            if (
                re.match(r"^[\w.-]+(?:\[[\w,.-]+\])?(?:\s*(?:[~<>!]|$))", line)
                and "==" not in line
            ):
                add(
                    n,
                    "Unpinned requirement",
                    "Dependency",
                    "Low",
                    "This requirement lacks an exact version.",
                    "Installations may differ without a separate lock.",
                    "Use a reviewed lock file for deployments.",
                )
    if path.endswith(".json") and "[REDACTED]" not in source:
        try:
            json.loads(source)
        except json.JSONDecodeError as e:
            add(
                e.lineno,
                "Invalid JSON",
                "QA",
                "Medium",
                e.msg,
                "Strict JSON parsers reject this file.",
                "Check the syntax or use a JSONC-aware parser.",
            )
    return issues[:50]


def context_files(files, role, issues):
    paths = [i["path"] for i in issues]

    def score(p):
        return (
            p not in paths,
            Path(p).name not in MANIFESTS
            if role == "Dependency"
            else p.endswith((".json", ".toml")),
            len(files[p]),
        )

    selected = {}
    remaining = 18000
    for p in sorted(files, key=score):
        if role == "Security" or (
            role == "Dependency" and Path(p).name not in MANIFESTS
        ):
            continue
        if role == "Remediation" and (
            p not in paths or "test" in p.lower() or "[REDACTED]" in files[p]
        ):
            continue
        snippet = files[p][: min(remaining, 6000)]
        selected[p] = snippet
        remaining -= len(snippet)
        if remaining <= 0 or len(selected) >= 15:
            break
    return selected
