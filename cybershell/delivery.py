"""Project exports and explicitly confirmed new-branch publication."""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from . import github
from .engine import unified
from .scope import check_link, checkout_prefix, filtered, traversal_error
from .snapshot import SKIP, linked, project_source, redact, repository


def local_entries(root):
    count = 0
    for folder, dirs, names in os.walk(
        root, followlinks=False, onerror=traversal_error
    ):
        base = Path(folder)
        dirs[:] = [
            d
            for d in dirs
            if not linked(base / d)
            and d.lower() not in SKIP
            and (not d.startswith(".") or d == ".github")
        ]
        count += len(dirs) + len(names)
        if count > 20000:
            raise ValueError("Too many files to export.")
        for name in sorted(names):
            path = base / name
            check_link(path)
            if not linked(path) and path.is_file():
                yield (
                    path.relative_to(root).as_posix(),
                    lambda path=path: path.open("rb"),
                    bool(path.stat().st_mode & 0o111),
                )


def archive_entries(project, stats):
    sha = project["revision"]
    fetch = (
        github.authenticated_download
        if project.get("authenticated")
        else github.download
    )
    with zipfile.ZipFile(fetch(project["name"], sha)) as archive:
        if archive.comment != sha.encode():
            raise ValueError("Commit mismatch. Export stopped.")
        executable = {
            "/".join(m.filename.split("/")[1:])
            for m in archive.infolist()
            if m.external_attr >> 16 & 0o111
        }
        for path, stream in filtered(github.entries(archive), stats=stats):
            yield path, stream, path in executable


def export_zip(store, project):
    edits = store.get("copy", project.get("head"), {})
    stats = {}
    if project.get("github"):
        entries = archive_entries(project, stats)
    else:
        root = repository(project["path"])
        entries = filtered(
            local_entries(root), root, project.get("includeUntracked", False), stats
        )
    output = io.BytesIO()
    omitted = 0
    seen = set()
    expected = {p.casefold(): p for p in edits}
    if len(expected) != len(edits):
        raise ValueError(
            "Approved filenames differ only by case. Resolve the conflict before exporting."
        )
    emitted = set()
    remaining = 80 * 1024 * 1024
    with zipfile.ZipFile(output, "w") as archive:
        for path, opener, executable in entries:
            target = expected.get(path.casefold())
            if target and (target != path or target in emitted):
                raise ValueError(
                    f"Conflicting filename for {target}. Check spelling and case before exporting."
                )
            parts = path.split("/")
            if (
                any(
                    p.lower() in SKIP
                    or (
                        p.startswith(".")
                        and p
                        not in {
                            ".gitignore",
                            ".cybershellignore",
                            ".github",
                            ".gitattributes",
                            ".editorconfig",
                            ".dockerignore",
                        }
                    )
                    or p.endswith((".", " "))
                    for p in parts
                )
                or re.search(r'[\x00-\x1f\\:*?"<>|]', path)
                or re.search(
                    r"(?i)secret|credential|auth\.json|private.key|service.account|id_(rsa|ed25519)|\.(db|pem|key|pfx|p12|sqlite3?|log|pyc|zip|tar|gz|exe)$",
                    path,
                )
                or path.casefold() in seen
            ):
                omitted += 1
                continue
            with opener() as stream:
                data = stream.read(min(remaining, 16 * 1024 * 1024) + 1)
            remaining -= len(data)
            if remaining < 0 or len(data) > 16 * 1024 * 1024:
                raise ValueError(
                    "ZIP limited to 80 MiB total and 16 MiB per file. Use the patch instead."
                )
            if path in edits:
                original = data.decode("utf8")
                if original.replace("\r\n", "\n") != edits[path]["base"]:
                    raise ValueError("Source changed. Download your patch instead.")
                text = edits[path]["text"]
                data = (
                    text.replace("\n", "\r\n") if "\r\n" in original else text
                ).encode()
            decoded = data.decode("utf8", errors="replace")
            if (
                b"PRIVATE KEY-----" in data
                or (
                    b"\0" in data
                    and Path(path).suffix.lower()
                    not in {
                        ".png",
                        ".jpg",
                        ".jpeg",
                        ".webp",
                        ".gif",
                        ".ico",
                        ".woff",
                        ".woff2",
                        ".ttf",
                    }
                )
                or (b"\0" not in data and redact(decoded) != decoded)
            ):
                omitted += 1
                continue
            seen.add(path.casefold())
            entry = zipfile.ZipInfo(path)
            entry.create_system = 3
            entry.external_attr = (0o100755 if executable else 0o100644) << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
            if path in edits:
                emitted.add(path)
        if not seen or emitted != set(edits):
            raise ValueError(
                "Cannot export all approved files. Download your patch instead."
            )
    return output.getvalue(), omitted + stats["excluded"]


def patch_prefix(project):
    if project.get("github") or project.get("sample"):
        return ""
    prefix = checkout_prefix(Path(project["path"]))
    if prefix != project.get("gitPrefix", prefix):
        raise ValueError(
            "Git root changed. Verify the original checkout before exporting a patch."
        )
    if prefix and (
        not re.fullmatch(r"[\w ./@+()\[\],&=-]+", prefix) or redact(prefix) != prefix
    ):
        raise ValueError(
            "This subfolder cannot be represented safely in a patch. Import the Git root instead."
        )
    return prefix


def individual_patch(project, patch):
    prefix = patch_prefix(project)
    path = patch["path"]
    header = f"--- a/{path}\n+++ b/{path}\n"
    if not patch["diff"].startswith(header):
        raise ValueError("Patch header does not match the reviewed file.")
    return (
        f"--- a/{prefix}{path}\n+++ b/{prefix}{path}\n" + patch["diff"][len(header) :]
    )


def details(store, project, *, checkout=True):
    head = project.get("head")
    edits = store.get("copy", head, {})
    prefix = patch_prefix(project) if checkout and edits else ""
    patch = "".join(
        unified(prefix + p, e["base"], e["text"]) for p, e in sorted(edits.items())
    )
    return dict(
        head=head,
        patch=patch,
        prefix=prefix,
        paths=sorted(edits),
        branch="cybershell/" + head if head else "",
        cli=bool(project.get("github") and shutil.which("gh")),
    )


def gh(repo, route, data=None, *, git_api=True):
    # No shell, checkout, local hooks, tokens in arguments or inherited GH_HOST.
    args = [
        "gh",
        "api",
        "--hostname",
        "github.com",
        "repos/" + repo + ("/git/" if git_api else "/") + route,
        "--method",
        "GET" if data is None else "POST",
    ]
    if data is not None:
        args.extend(["--input", "-"])
    with tempfile.TemporaryDirectory() as tmp:
        try:
            result = subprocess.run(
                args,
                input=json.dumps(data).encode() if data else None,
                cwd=tmp,
                env=github.cli_env(),
                capture_output=True,
                timeout=35,
            )
            if result.returncode == 0:
                return json.loads(result.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    raise ValueError(
        "GitHub could not confirm publication. Check gh auth login, write access and existing branches before retrying."
    )


def publish(store, project, confirmation):
    repo = project["name"]
    if (
        not project.get("github")
        or not project.get("head")
        or confirmation
        != {"repo": repo, "head": project["head"], "revision": project["revision"]}
        or github.slug(project["path"]) != repo
    ):
        raise ValueError(
            "Confirm the current GitHub destination, revision and working copy."
        )
    edits = store.get("copy", project["head"])
    project_source(store, project)
    base = project["revision"]
    tree = gh(repo, "commits/" + base)["tree"]["sha"]
    entries = gh(repo, "trees/" + tree + "?recursive=1")
    by_path = {x["path"]: x for x in entries["tree"]}
    changes = []
    for path, edit in edits.items():
        entry = by_path.get(path, {})
        for ending in ("\n", "\r\n"):
            raw = edit["base"].replace("\n", ending).encode()
            blob = hashlib.sha1(
                b"blob " + str(len(raw)).encode() + b"\0" + raw
            ).hexdigest()
            if entry.get("mode") in {"100644", "100755"} and entry.get("sha") == blob:
                break
        else:
            raise ValueError(
                "Cannot verify original Git blob. Use the patch with a clean checkout."
            )
        if edit["base"] != edit["text"]:
            changes.append(
                dict(
                    path=path,
                    mode=entry["mode"],
                    type="blob",
                    content=edit["text"].replace("\n", ending),
                )
            )
    if not changes:
        raise ValueError("No approved changes to publish.")
    new = gh(repo, "trees", dict(base_tree=tree, tree=changes))["sha"]
    commit = gh(
        repo,
        "commits",
        dict(tree=new, parents=[base], message="Apply reviewed CyberShell fixes"),
    )["sha"]
    branch = "cybershell/" + project["head"]
    gh(repo, "refs", dict(ref="refs/heads/" + branch, sha=commit))
    return dict(
        url="https://github.com/"
        + repo
        + "/compare/"
        + base
        + "..."
        + branch
        + "?expand=1"
    )
