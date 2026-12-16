"""Run the fixed comparison. The default path is entirely offline."""

import argparse
import json

from cybershell.evaluation import FIXTURES

from .controls import controls
from .report import assemble, markdown, write
from .trials import measure


def run(codex=False, output=None, *, fixture=None, report_path=None):
    checks = controls()
    if not all(item["passed"] for item in checks["boundaries"]):
        raise RuntimeError(
            "A policy control failed. No evaluation trials were started."
        )
    repair, regression = checks["edits"]
    if (
        repair["comparison"] != "Passed"
        or regression["comparison"] != "Failed"
        or not regression["regressions"]
    ):
        raise RuntimeError(
            "The SQL controls did not distinguish the fix from the regression."
        )

    def save(cohort):
        result = assemble(cohort, checks)
        write(output, json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        write(report_path, markdown(result))

    cohort = measure(codex, fixture, save)
    return assemble(cohort, checks)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--with-codex",
        action="store_true",
        help="Authorize up to 8 ChatGPT calls per project, 24 for all three",
    )
    cli.add_argument("--fixture", choices=list(FIXTURES.values()))
    cli.add_argument("--output", help="Write JSON with measurements and hashes")
    cli.add_argument("--markdown", help="Write the readable report")
    args = cli.parse_args()
    data = run(
        args.with_codex, args.output, fixture=args.fixture, report_path=args.markdown
    )
    if any(r["state"] != "Completed" for r in data["trials"]):
        raise SystemExit(1)
