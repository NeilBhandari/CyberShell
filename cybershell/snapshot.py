"""Bounded read-only ingestion. Never import modules, evaluate manifests or run project scripts."""

import ast
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path

from .dependencies import unpinned
from .scope import check_link, filtered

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
        if "policy" not in summary and not historical:
            raise ValueError(
                "Re-import this GitHub URL to refresh the repository exclusions."
            )
    else:
        files, hashes, summary = snapshot(
            repository(project["path"]),
            disk_hashes=disk_hashes,
            include_untracked=project.get("includeUntracked", False),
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


def scope_id(hashes):
    return digest(json.dumps(hashes, sort_keys=True))


def snapshot(root, *, disk_hashes=None, include_untracked=False):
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
                check_link(p)
                if not linked(p) and p.is_file():
                    yield p.relative_to(root).as_posix(), lambda path=p: path.open("rb")

    return scan_entries(
        entries(),
        disk_hashes=disk_hashes,
        root=root,
        include_untracked=include_untracked,
    )


def scan_entries(entries, *, disk_hashes=None, root=None, include_untracked=False):
    stats = {}
    files, hashes = {}, {}
    masked_checks = {}
    total = skipped = 0
    for rel, open_stream in filtered(entries, root, include_untracked, stats):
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
        if rel.endswith((".py", ".json")) and "[REDACTED]" in files[rel]:
            masked_checks[rel] = analyze(rel, text, raw_local=True)
    if not files:
        raise ValueError(
            "No eligible source files. Check ignore rules or opt in to untracked files."
        )
    summary = {
        "files": len(files),
        "maskedChecks": masked_checks,
        "skipped": skipped + stats["excluded"],
        **stats,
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


def analyze(path, source, *, raw_local=False):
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
        if not raw_local and line == "[REDACTED]":
            add(
                n,
                "Sensitive-looking assignment redacted",
                "Security",
                "Medium",
                "The redaction filter masked this line.",
                "A value matched a protection rule. Its validity is unknown.",
                "Check the original locally. Keep live credentials outside source control.",
            )
    if path.endswith(".py") and (raw_local or "[REDACTED]" not in source):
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
                                ("A function" if raw_local else node.name)
                                + " uses a mutable literal as a parameter default.",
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
                "Invalid Python syntax in a masked file." if raw_local else exc.msg,
                "The file cannot be parsed by this Python version.",
                "Correct the syntax and rerun tests.",
            )
        except (ValueError, RecursionError, OverflowError):
            raise ValueError("Source too complex to parse safely.")
    if Path(path).name == "requirements.txt":
        for n, line in enumerate(lines, 1):
            if unpinned(line):
                add(
                    n,
                    "Unpinned requirement",
                    "Dependency",
                    "Low",
                    "This requirement lacks an exact version.",
                    "Installations may differ without a separate lock.",
                    "Use a reviewed lock file for deployments.",
                )
    if path.endswith(".json") and (raw_local or "[REDACTED]" not in source):
        try:
            json.loads(source)
        except json.JSONDecodeError as e:
            add(
                e.lineno,
                "Invalid JSON",
                "QA",
                "Medium",
                "Invalid JSON syntax in a masked file." if raw_local else e.msg,
                "Strict JSON parsers reject this file.",
                "Check the syntax or use a JSONC-aware parser.",
            )
    return issues[:51]


def context_windows(files, role, issues):
    """Give first priority to cited lines, then substantial application code."""
    targets = {}
    for i in issues:
        targets.setdefault(i["path"], i.get("line", 1))

    # Prefer direct collaborators of entry points and of cited code.
    entries = {"app", "main", "api", "server", "index", "engine"}
    imports = Counter()
    for path, source in files.items():
        if Path(path).stem in entries or path in targets:
            for match in re.findall(
                r"(?m)^\s*(?:from|import|require)\b[^\n]{1,240}", source[:12000]
            ):
                imports.update(set(re.findall(r"[\w-]+", match)))

    def score(p):
        file = Path(p)
        metadata = file.suffix.lower() in (
            ".md",
            ".json",
            ".toml",
            ".yaml",
            ".yml",
            ".css",
            ".txt",
            ".html",
        )
        test = (
            any(
                part.lower()
                in ("tests", "test", "benchmarks", "e2e", "fixtures", "examples")
                for part in file.parts
            )
            or file.name.startswith("test_")
            or ".spec." in file.name
        )
        weight = min(len(files[p]), 50000)
        return (
            p not in targets,
            metadata,
            test,
            file.stem not in entries,
            -min(3, imports[file.stem]),
            -weight,
            p,
        )

    if role == "Security":
        return {}, {}
    candidates = [
        p
        for p in sorted(files, key=score)
        if files[p].strip()
        and (role != "Dependency" or Path(p).name in MANIFESTS)
        and (
            role != "Remediation"
            or (
                p in targets
                and "test" not in p.lower()
                and "[REDACTED]" not in files[p]
            )
        )
        and (role != "Verification" or p in targets)
    ][:15]
    selected, ranges = {}, {}
    remaining = 18000
    for pos, p in enumerate(candidates):
        lines = files[p].splitlines(keepends=True)
        cited = p in targets
        anchor = targets.get(p, 1) - 1
        if not 0 <= anchor < len(lines):
            continue
        slots = min(8, len(candidates) - pos)
        budget = min(remaining, 6000 if cited else min(6000, remaining // slots))
        if len(lines[anchor]) > budget:
            continue
        left = right = anchor
        size = len(lines[anchor])
        while True:
            old = size
            if left > 0 and size + len(lines[left - 1]) <= budget:
                left -= 1
                size += len(lines[left])
            if right + 1 < len(lines) and size + len(lines[right + 1]) <= budget:
                right += 1
                size += len(lines[right])
            if size == old:
                break
        selected[p] = "".join(lines[left : right + 1])
        ranges[p] = dict(firstLine=left + 1, lastLine=right + 1, totalLines=len(lines))
        if cited and p.endswith(".py") and "[REDACTED]" not in files[p]:
            try:
                tree = ast.parse(files[p])
                symbols = [
                    node
                    for node in ast.walk(tree)
                    if isinstance(
                        node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                    )
                    and node.lineno <= anchor + 1 <= (node.end_lineno or node.lineno)
                ]
                if symbols:
                    ranges[p]["symbol"] = max(
                        symbols, key=lambda node: node.lineno
                    ).name[:100]
            except (SyntaxError, ValueError, RecursionError, OverflowError):
                pass
        remaining -= size
        if remaining < 80:
            break
    return selected, ranges


def context_files(files, role, issues):
    return context_windows(files, role, issues)[0]


def visible(item, ranges):
    window = ranges.get(item["path"])
    return bool(
        window
        and not item.get("unlocated")
        and window["firstLine"] <= item["line"] <= window["lastLine"]
    )
