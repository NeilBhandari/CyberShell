"""Offline review for CI. The two paths must be independent source snapshots."""

import argparse
import sys
from pathlib import Path

from .compare import SEVERITIES, compare, gate, quick
from .evidence import bundle
from .snapshot import repository, snapshot


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("head")
    parser.add_argument("--base")
    parser.add_argument(
        "--fail-on",
        type=str.capitalize,
        choices=SEVERITIES,
        default="High",
        help="Minimum blocking severity (default High). Only new findings count with --base.",
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        head = quick(snapshot(repository(args.head), comparison=True))
        if args.base:
            data = compare(
                quick(snapshot(repository(args.base), comparison=True)),
                head,
                args.fail_on,
            )
            code = {"Blocked": 1, "Inconclusive": 2, "Passed": 0}[data["state"]]
        else:
            data = {**head, **gate(head["findings"], args.fail_on)}
            incomplete = head["state"] != "Completed" or all(
                p["check"] == "Masking only" for p in head["files"]
            )
            code = 1 if data["blocking"] else 2 if incomplete else 0
            data["decision"] = ["Passed", "Blocked", "Inconclusive"][code]
        with args.output.open("xb") as stream:
            stream.write(bundle(data))
        print(
            "CyberShell Quick",
            [
                "Passed with warnings" if data["warnings"] else "Passed",
                "Blocked",
                "Inconclusive",
            ][code],
            len(head["findings"]),
            "head findings",
            f"({args.fail_on}+ threshold, {data['blocking']} blocking, {data['warnings']} below threshold)",
        )
        return code
    except (ValueError, OSError) as exc:
        print("Review incomplete.", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
