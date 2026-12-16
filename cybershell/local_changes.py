"""Explicit local handoff. Only write already approved, existing source files."""

import ctypes
import hashlib
import os
import stat
import sys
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
    preview = details(store, project, checkout=False)
    preview["paths"] = list(changes)
    preview["review"] = digest(str(root) + "\0" + head + "\0" + preview["patch"])
    return preview, changes


class WriteConflict(ValueError):
    """The destination changed, and our replacement is not in place."""


def displaced(temp):
    return Path(str(temp) + ".bak") if os.name == "nt" else temp


def exchange(temp, path):
    """Install the staged file without discarding the actual displaced file."""
    if os.name != "nt":
        original, staged = path.stat(), temp.stat()
        if (original.st_uid, original.st_gid) != (staged.st_uid, staged.st_gid) or (
            hasattr(os, "listxattr") and (os.listxattr(path) or os.listxattr(temp))
        ):
            raise ValueError(
                "File ownership or extended attributes require manual patching."
            )
        libc = ctypes.CDLL(None, use_errno=True)
        if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
            # RENAME_EXCHANGE keeps the previous inode at temp.
            result = libc.renameat2(-100, os.fsencode(temp), -100, os.fsencode(path), 2)
        elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
            result = libc.renamex_np(os.fsencode(temp), os.fsencode(path), 2)
        else:
            raise ValueError("Safe file exchange unavailable. Use Save patch instead.")
        if result:
            number = ctypes.get_errno()
            raise OSError(number, os.strerror(number))
        return
    # ReplaceFileW preserves the destination ACL and streams. Keep a same-volume
    # fallback for Windows' partial-rename failure modes until replacement succeeds.
    from ctypes import wintypes

    swap = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    swap.argtypes = [wintypes.LPCWSTR] * 3 + [
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    swap.restype = wintypes.BOOL
    fallback = displaced(temp)
    if not swap(str(path), str(temp), str(fallback), 0, None, None):
        error = ctypes.get_last_error()
        if fallback.exists() and not path.exists():
            fallback.rename(path)
        raise ctypes.WinError(error)


def install(temp, path):
    exchange(temp, path)


def matches(path, data, mode):
    if linked(path):
        return False
    st = path.stat()
    return (
        stat.S_ISREG(st.st_mode)
        and st.st_nlink == 1
        and stat.S_IMODE(st.st_mode) == mode
        and st.st_size == len(data)
        and path.read_bytes() == data
    )


def verify_journal(root, project, changes):
    # A crash can occur between the OS exchange and verification. Never
    # report a successful recovery while an unidentified version survives.
    known = []
    for name, staged in project.get("pendingFiles", {}).items():
        path, _ = checked_path(root, name)
        change = changes[name]
        for basename in staged:
            if (
                not basename.startswith(".cybershell-")
                or Path(basename).name != basename
            ):
                raise ValueError("Invalid recovery filename.")
            temp = path.with_name(basename)
            for candidate in {temp, displaced(temp), displaced(displaced(temp))}:
                if not candidate.exists():
                    continue
                if not any(
                    matches(candidate, change[side].encode(), change["mode"])
                    for side in ("before", "after")
                ):
                    raise ValueError(
                        f"An additional save for {name} is in {candidate.name} beside it. "
                        "Move that file to a safe location and compare it before retrying recovery."
                    )
                known.append(candidate)
    for candidate in known:
        candidate.unlink(missing_ok=True)


def replace(root, name, original, replacement, mode, journal):
    path, _ = checked_path(root, name)
    content = replacement.encode()
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=".cybershell-", delete=False
        ) as stream:
            temp = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        temp.chmod(mode)
        if read(root, name) != (original, mode):
            raise WriteConflict(
                f"{name} changed before writing. Your edit was preserved."
            )
        journal(name, temp)
        install(temp, path)
        old = displaced(temp)
        temp = None  # The exchanged file is now user data, never blindly unlink it.
        if matches(old, original.encode(), mode):
            old.unlink()
            return
        # Another writer saved after the last check. Exchange back only if our
        # version is still installed. Also verify what the second swap displaced.
        if matches(path, content, mode):
            exchange(old, path)
            old = displaced(old)
            if matches(old, content, mode):
                old.unlink()
                raise WriteConflict(
                    f"{name} was saved during the write. The editor's version was restored."
                )
        raise ValueError(
            f"Concurrent saves on {name}. Preserve the additional version in {old.name}."
        )
    finally:
        if temp is not None and temp.exists() and matches(temp, content, mode):
            temp.unlink()


def write_batch(store, project, backup, *, undo, recover=False):
    root = root_for(project)
    changes = backup["files"]
    if recover:
        verify_journal(root, project, changes)
    # Interrupted Apply needs only paths whose replacement might have begun.
    # A rollback always restores the whole original batch.
    if recover and project.get("head") and "pendingPaths" in project:
        changes = {name: changes[name] for name in project["pendingPaths"]}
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
    pending = dict(project, pendingLocal=key, pendingFiles={})
    if not undo:
        pending["pendingPaths"] = []
    store.batch(("local_backup", key, backup), ("project", project["id"], pending))
    done = []
    uncertain = None

    def journal(name, temp):
        nonlocal uncertain
        if name not in done:
            uncertain = name
            if not undo:
                pending["pendingPaths"] = [*done, name]
        pending["pendingFiles"].setdefault(name, []).append(temp.name)
        store.put("project", project["id"], pending)

    try:
        for name in todo:
            change = changes[name]
            try:
                replace(root, name, change[src], change[dst], change["mode"], journal)
            except WriteConflict:
                uncertain = None
                raise
            done.append(name)
            uncertain = None
        for name, change in changes.items():
            if read(root, name) != (change[dst], change["mode"]):
                raise ValueError(f"{name} was edited during the write.")
        updated = dict(project)
        if not (recover and updated.get("head")):
            updated["localVersion"] = os.urandom(12).hex()
        updated.pop("pendingLocal", None)
        updated.pop("pendingPaths", None)
        updated.pop("pendingFiles", None)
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
        docs.extend(issues.superseded(store, updated))
        store.batch(*docs)
    except Exception as failure:
        # Never roll back an untouched editor save. Keep uncertain operations
        # in the recovery journal when the OS cannot confirm their outcome.
        try:
            if not undo:
                pending["pendingPaths"] = done + ([uncertain] if uncertain else [])
                store.put("project", project["id"], pending)
            for name in reversed(done):
                change = changes[name]
                replace(root, name, change[dst], change[src], change["mode"], journal)
            verify_journal(root, pending, changes)
            for name in done + ([uncertain] if uncertain else []):
                change = changes[name]
                if read(root, name) != (change[src], change["mode"]):
                    raise ValueError("Destination changed unexpectedly.")
            if not undo:
                store.discard_failed_apply(project, key)
            else:
                store.put("project", project["id"], project)
        except Exception as exc:
            raise ValueError(
                "Write interrupted. The backup is saved. Open Repositories to recover."
                + (" " + str(failure) if type(failure) is ValueError else "")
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
