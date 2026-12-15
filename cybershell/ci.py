"""Offline review for CI. The two paths must be independent source snapshots."""

import argparse
import sys
from pathlib import Path

from .compare import compare, quick
from .evidence import bundle
from .snapshot import repository, snapshot


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("head")
    parser.add_argument("--base")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        head = quick(snapshot(repository(args.head)))
        if args.base:
            data = compare(quick(snapshot(repository(args.base))), head)
            code = {"Blocked": 1, "Inconclusive": 2, "Passed": 0}[data["state"]]
        else:
            data = head
            code = (
                2
                if head["state"] != "Completed"
                or all(p["check"] == "Masking only" for p in head["files"])
                else int(
                    any(f["severity"] in ("Critical", "High") for f in head["findings"])
                )
            )
        with args.output.open("xb") as stream:
            stream.write(bundle(data))
        print(
            "CyberShell Quick",
            ["Passed", "Blocked", "Inconclusive"][code],
            len(head["findings"]),
            "head findings",
        )
        return code
    except (ValueError, OSError) as exc:
        print("Review incomplete.", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
