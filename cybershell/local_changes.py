"""Explicit local handoff. Only write already approved, existing source files."""

import hashlib
import os
import stat
import tempfile
import time
from pathlib import Path

from . import issues
from .delivery import details
from .models import SAMPLE
from .snapshot import digest, linked, redact, repository, snapshot


def root_for(project):
    if project.get("github") or project.get("sample"):
        raise ValueError("Only imported local folders support this operation.")
    root = repository(project["path"])
    if root.is_relative_to(SAMPLE):
        raise ValueError("Sample files cannot be changed.")
    return root


def checked_path(root, name):
    parts = name.split("/")
    if any(
        not p or p.startswith(".") or p.endswith((" ", ".")) or "\\" in p or ":" in p
        for p in parts
    ):
        raise ValueError("Invalid local file path.")
    path = root
    for part in parts:
        path = path / part
        if linked(path):
            raise ValueError("Linked files and folders cannot be changed.")
    if path.resolve(strict=True) != path or path.is_relative_to(SAMPLE):
        raise ValueError("The local destination changed.")
    st = path.stat()
    if (
        not stat.S_ISREG(st.st_mode)
        or st.st_nlink != 1
        or st.st_size > 200000
        or not st.st_mode & stat.S_IWUSR
        or st.st_mode & (stat.S_ISUID | stat.S_ISGID)
    ):
        raise ValueError(
            f"Cannot replace {name}. Check size, links and write permissions."
        )
    return path, stat.S_IMODE(st.st_mode)


def read(root, name):
    path, mode = checked_path(root, name)
    with path.open("rb") as stream:
        data = stream.read(200001)
    if len(data) > 200000:
        raise ValueError(f"{name} is too large.")
    return data.decode("utf8"), mode


def preflight(store, project):
    root = root_for(project)
    head = project.get("head")
    run = store.get("run", head)
    if (
        not head
        or project.get("pendingLocal")
        or not run
        or run["project"] != project["id"]
        or not run.get("fix")
        or run["state"] != "Completed"
        or not run["patches"]
        or any(p["state"] != "Approved" for p in run["patches"])
    ):
        raise ValueError("Choose a reviewed and approved working copy first.")
    audit = store.get("run", run["fix"]["audit"])
    edits = store.get("copy", head, {})
    raw_hashes = {}
    files, hashes, _ = snapshot(
        root,
        disk_hashes=raw_hashes,
        include_untracked=project.get("includeUntracked", False),
    )
    expected = {
        **run["hashes"],
        **{name: digest(edit["base"]) for name, edit in edits.items()},
    }
    if audit and "diskHashes" not in audit:
        raise ValueError(
            "This audit predates local backups. Save the patch or repeat the audit and fix before writing."
        )
    if (
        not audit
        or audit["project"] != project["id"]
        or hashes != expected
        or audit.get("diskHashes") != raw_hashes
    ):
        raise ValueError(
            "Source changed since the audit. Save the patch and run a fresh audit."
        )
    changes = {}
    for name, edit in sorted(edits.items()):
        base, text = edit["base"], edit["text"]
        if base == text:
            continue
        if (
            files.get(name) != base
            or redact(text) != text
            or "\r" in text
            or any(
                marker in base + text
                for marker in ("\0", "[REDACTED]", "\ufffd", "PRIVATE KEY-----")
            )
        ):
            raise ValueError("Only reviewed, unmasked source files can be written.")
        before, mode = read(root, name)
        if (
            before.replace("\r\n", "\n") != base
            or hashlib.sha256(before.encode()).hexdigest() != raw_hashes[name]
        ):
            raise ValueError(f"{name} changed. Refresh and review again.")
        remainder = before.replace("\r\n", "")
        if "\r" in remainder or ("\r\n" in before and "\n" in remainder):
            raise ValueError(f"{name} has mixed line endings. Use Save patch instead.")
        after = text.replace("\n", "\r\n") if "\r\n" in before else text
        if len(after.encode()) > 200000:
            raise ValueError(f"{name} exceeds the source limit.")
        changes[name] = dict(before=before, after=after, mode=mode)
    if not changes:
        raise ValueError("No approved changes to write.")
    preview = details(store, project)
    preview["paths"] = list(changes)
    preview["review"] = digest(str(root) + "\0" + head + "\0" + preview["patch"])
    return preview, changes


def install(temp, path):
    if os.name != "nt":
        original, staged = path.stat(), temp.stat()
        if (original.st_uid, original.st_gid) != (staged.st_uid, staged.st_gid) or (
            hasattr(os, "listxattr") and (os.listxattr(path) or os.listxattr(temp))
        ):
            raise ValueError(
                "File ownership or extended attributes require manual patching."
            )
        os.replace(temp, path)
        return
    # ReplaceFileW preserves the destination ACL and streams. Keep a same-volume
    # fallback for Windows' partial-rename failure modes until replacement succeeds.
    import ctypes
    from ctypes import wintypes

    swap = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    swap.argtypes = [wintypes.LPCWSTR] * 3 + [
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    swap.restype = wintypes.BOOL
    fallback = Path(str(temp) + ".bak")
    if not swap(str(path), str(temp), str(fallback), 0, None, None):
        error = ctypes.get_last_error()
        if fallback.exists() and not path.exists():
            fallback.rename(path)
        raise ctypes.WinError(error)
    fallback.unlink(missing_ok=True)


def replace(root, name, original, replacement, mode):
    path, _ = checked_path(root, name)
    # Same directory keeps the rename on a single volume.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=".cybershell-", delete=False
        ) as stream:
            temp = Path(stream.name)
            stream.write(replacement.encode())
            stream.flush()
            os.fsync(stream.fileno())
        temp.chmod(mode)
        if read(root, name) != (original, mode):
            raise ValueError(
                f"{name} changed before writing. No further files were replaced."
            )
        install(temp, path)
        temp = None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def write_batch(store, project, backup, *, undo, recover=False):
    root = root_for(project)
    changes = backup["files"]
    src, dst = ("after", "before") if undo else ("before", "after")
    todo = []
    for name, change in changes.items():
        current, mode = read(root, name)
        if recover and (current, mode) == (change[dst], change["mode"]):
            continue
        if (current, mode) != (change[src], change["mode"]):
            raise ValueError(
                f"{name} changed. Your edits were left intact. Reconcile the file before retrying."
            )
        todo.append(name)
    # Commit a recovery marker and the exact pre-write bytes before touching disk.
    key = backup["head"]
    pending = dict(project, pendingLocal=key)
    store.batch(("local_backup", key, backup), ("project", project["id"], pending))
    done = []
    try:
        for name in todo:
            change = changes[name]
            replace(root, name, change[src], change[dst], change["mode"])
            done.append(name)
        for name, change in changes.items():
            if read(root, name) != (change[dst], change["mode"]):
                raise ValueError(f"{name} was edited during the write.")
        updated = dict(project)
        updated.pop("pendingLocal", None)
        if undo:
            updated.pop("backup", None)
            if backup.get("previous"):
                updated["backup"] = backup["previous"]
        else:
            updated.pop("head")
            updated["backup"] = key
        updated.pop("advisories", None)
        updated.pop("imported", None)
        run = store.get("run", key)
        outcome = (
            "Recovered the interrupted write. Approved edits remain in CyberShell."
            if recover and updated.get("head")
            else "Rolled back the local changes."
            if undo
            else "Applied to the original local repository."
        )
        run["fix"]["outcome"] = outcome
        run["events"].append(dict(at=time.time(), message=outcome))
        docs = [("project", project["id"], updated), ("run", key, run)]
        if undo and not updated.get("head"):
            docs.extend(reopened(store, key))
        store.batch(*docs)
    except Exception:
        # Undo a partial write only where the destination still contains our bytes.
        try:
            for name in reversed(done):
                change = changes[name]
                replace(root, name, change[dst], change[src], change["mode"])
            for name in todo:
                change = changes[name]
                if read(root, name) != (change[src], change["mode"]):
                    raise ValueError("Destination changed unexpectedly.")
            store.put("project", project["id"], project)
        except Exception as exc:
            raise ValueError(
                "Write interrupted. The backup is saved. Open Repositories to recover."
            ) from exc
        raise
    return dict(count=len(changes), backup=updated.get("backup"), outcome=outcome)


def reopened(store, head):
    """Reopen every affected finding while retaining individual fix records."""
    while head:
        approved = store.get("run", head)
        info = approved["fix"]
        original = store.get("run", info["audit"])
        for item in original["findings"]:
            if item.get("fixedBy") == head:
                yield issues.record(store, original, item, "Restored", via=head)
                item.pop("fixedBy")
                item["status"] = info.get("originalStatus", "Needs review")
        yield "run", original["id"], original
        head = approved.get("head")


def apply(store, project, head, review):
    preview, changes = preflight(store, project)
    if head != project.get("head") or preview["review"] != review:
        raise ValueError(
            "The approved copy no longer matches this preview. Reopen the diff."
        )
    backup = dict(
        head=head,
        project=project["id"],
        root=project["path"],
        files=changes,
        previous=project.get("backup"),
        created=time.time(),
    )
    return write_batch(store, project, backup, undo=False)


def rollback(store, project, key):
    root_for(project)
    pending = project.get("pendingLocal")
    if key != (pending or project.get("backup")) or (
        project.get("head") and not pending
    ):
        raise ValueError(
            "The working copy or backup changed. Refresh before rolling back."
        )
    backup = store.get("local_backup", key)
    if (
        not backup
        or backup["project"] != project["id"]
        or backup["root"] != project["path"]
    ):
        raise ValueError("No matching local backup.")
    return write_batch(store, project, backup, undo=True, recover=bool(pending))
