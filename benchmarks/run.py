"""Run from the repo root with python -m benchmarks.run [--with-codex]."""

import argparse
import json
from pathlib import Path

from cybershell.engine import Engine, create
from cybershell.models import SAMPLE, Audit
from cybershell.store import Store


def run(codex, output):
    rows = []
    for mode in ["Quick", "Solo", "Standard"] if codex else ["Quick"]:
        db = Store(":memory:")
        db.put("project", "sample", {"name": "orbit-api", "path": str(SAMPLE)})
        request = Audit(project="sample", mode=mode, benchmark=True, consent=codex)
        result = Engine(db, create(db, request)).execute()
        row = {
            k: result[k]
            for k in (
                "mode",
                "state",
                "error",
                "duration",
                "metrics",
                "calls",
                "usage",
                "findings",
                "tasks",
                "strategy",
                "hashes",
            )
        }
        rows.append(row)
        print(mode, result["state"], result["error"], row["metrics"], flush=True)
        if output:
            Path(output).write_text(
                json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf8"
            )
        if result["state"] != "Completed":
            raise SystemExit(1)
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--with-codex",
        action="store_true",
        help="Use ChatGPT quota for the Solo and Standard comparison",
    )
    cli.add_argument("--output")
    args = cli.parse_args()
    run(args.with_codex, args.output)
