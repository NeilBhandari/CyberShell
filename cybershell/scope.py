"""One exclusion policy for audit, source, test and export readers."""

import os
import shutil
import subprocess
import tempfile

from pathspec import GitIgnoreSpec


def traversal_error(error):
    # os.walk otherwise silently treats unreadable directories as empty.
    raise ValueError(
        "Cannot read a source directory. Check access to "
        + (
            os.path.basename(error.filename)
            if error.filename
            else "the selected folder"
        )
        + " and retry. The file list is incomplete."
    ) from error


def checkout_root(root):
    return next((p for p in (root, *root.parents) if (p / ".git").exists()), None)


def checkout_prefix(root):
    base = checkout_root(root)
    return root.relative_to(base).as_posix() + "/" if base and root != base else ""


def git_paths(root, include_untracked):
    git_root = checkout_root(root)
    if not git_root:
        return None, None
    binary = shutil.which("git")
    if not binary:
        raise ValueError("Install Git to read tracked paths in this checkout.")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_OPTIONAL_LOCKS="0",
    )
    with tempfile.TemporaryDirectory() as tmp:
        args = [
            binary,
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=" + tmp,
            "-C",
            str(root),
            "ls-files",
            "--cached",
            "-z",
        ]
        if include_untracked:
            args.extend(["--others", "--exclude-standard"])
        try:
            with tempfile.TemporaryFile() as output:
                subprocess.run(
                    args,
                    cwd=tmp,
                    env=env,
                    stdout=output,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    check=True,
                )
                output.seek(0)
                data = output.read(8_000_001)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(
                "Could not verify the Git index. Check Git and the checkout."
            ) from exc
    if len(data) > 8_000_000:
        raise ValueError("Git index too large. Select a smaller subdirectory.")
    return git_root, {os.fsdecode(p) for p in data.split(b"\0") if p}


IGNORE = (".gitignore", ".cybershellignore")


def check_link(path):
    if path.name in IGNORE and (
        path.is_symlink() or getattr(path, "is_junction", lambda: False)()
    ):
        raise ValueError("Use plain files for repository ignore rules.")


def filtered(entries, root=None, include_untracked=False, stats=None):
    base, tracked = git_paths(root, include_untracked) if root else (None, None)
    prefix = (root.relative_to(base).as_posix() + "/") if base and root != base else ""
    rows = list(entries)
    rules = {}
    remaining = 512_000

    def add(path, opener):
        nonlocal remaining
        with opener() as f:
            raw = f.read(min(128_000, remaining) + 1)
        remaining -= len(raw)
        if remaining < 0 or len(raw) > 128_000:
            raise ValueError("Ignore rules exceed the supported size.")
        parent, _, name = path.rpartition("/")
        try:
            rules[parent, name] = GitIgnoreSpec.from_lines(
                raw.decode("utf-8-sig").splitlines()
            )
        except Exception as exc:
            raise ValueError(
                "Cannot read repository ignore rules. Check syntax and UTF-8 encoding."
            ) from exc

    if prefix:
        for folder in root.parents:
            for name in IGNORE:
                path = folder / name
                check_link(path)
                if path.is_file():
                    add(path.relative_to(base).as_posix(), lambda: path.open("rb"))
            if folder == base:
                break

    def ignored(path, directory_only=False):
        parts = path.split("/")
        # A negation cannot reopen a file beneath an excluded directory.
        for end in range(1, len(parts) + (0 if directory_only else 1)):
            for name in IGNORE:
                for start in reversed(range(end)):
                    spec = rules.get(("/".join(parts[:start]), name))
                    if spec is not None:
                        relative = "/".join(parts[start:end]) + (
                            "/" if end < len(parts) else ""
                        )
                        verdict = spec.check_file(relative).include
                        if verdict is True:
                            return True
                        if verdict is False:
                            break
        return False

    # Excluded directories cannot re-open themselves with a nested rule.
    for path, opener, *_ in sorted(rows, key=lambda row: row[0].count("/")):
        if path.split("/")[-1] in IGNORE:
            directory = (prefix + path).rpartition("/")[0]
            if not directory or not ignored(prefix + path, directory_only=True):
                add(prefix + path, opener)

    if stats is not None:
        stats.update(
            excluded=0,
            policy=("Tracked + untracked" if include_untracked else "Tracked only")
            if base
            else "Folder"
            if root
            else "GitHub snapshot",
        )
    for row in rows:
        if (tracked is not None and row[0] not in tracked) or (
            rules and ignored(prefix + row[0])
        ):
            if stats is not None:
                stats["excluded"] += 1
            continue
        yield row
