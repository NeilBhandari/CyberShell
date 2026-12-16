"""Keep recovery and background writers exclusive to one local server."""

import os
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def exclusive_workspace(location):
    if str(location) == ":memory:":
        yield
        return
    path = Path(location).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Leave the inode in place. Closing the handle (including a crash)
    # releases the OS lock without a race against the next startup.
    with path.with_name(path.name + ".lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                # Windows allows a lock range beyond the end of a file.
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(
                "Cannot lock this CyberShell workspace. Close any other server "
                "using this database and check folder permissions."
            ) from exc
        yield
