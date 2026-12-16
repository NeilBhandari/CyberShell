"""Offline paired correctness suite. The scanner sees ordinary source maps only."""

import argparse
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from cybershell import compare, languages
from cybershell.snapshot import scan_entries

BASE = Path(__file__).resolve().parent
PIN = "2033b04c2549c4fd8602977d4d1503056d27be0bd54e997493cb9f92a39c0ae0"


def load():
    raw = (BASE / "cases.json").read_text(encoding="utf8")
    if hashlib.sha256(raw.encode()).hexdigest() != PIN:
        raise ValueError(
            "The paired fixture file changed. Review its labels before updating the pin."
        )
    data = json.loads(raw)
    if len(data) < 100 or len({c["id"] for c in data}) != len(data):
        raise ValueError("Expected unique labeled examples.")
    for c in data:
        if (
            not c["rule"]
            or not 1 <= c["line"] <= len(c["bad"].splitlines())
            or c["bad"] == c["good"]
            or c["path"] in c["support"]
        ):
            raise ValueError("Invalid paired sample " + c["id"])
    return data


def scan(files):
    snapshot = scan_entries(
        [(p, lambda s=s: io.BytesIO(s.encode())) for p, s in files.items()]
    )
    if set(snapshot[0]) != set(files):
        raise ValueError("A case file was skipped.")
    result = compare.quick(snapshot)
    if result["state"] != "Completed" or any(
        f["check"].startswith("Masking only") for f in result["files"]
    ):
        raise ValueError("Cannot count an incomplete check as a clean control.")
    return [
        dict(path=i["path"], line=i["line"], rule=i["rule"]) for i in result["findings"]
    ]


def measure(case):
    started = perf_counter()
    bad, clean = (
        scan({**case["support"], case["path"]: case[k]}) for k in ("bad", "good")
    )
    expected = {k: case[k] for k in ("path", "line", "rule")}
    return dict(
        id=case["id"],
        language=case["language"],
        hit=expected in bad,
        bad=bad,
        clean=clean,
        ms=round((perf_counter() - started) * 1000, 3),
    )


def summarize(rows):
    size = len(rows)
    hits = sum(r["hit"] for r in rows)
    predictions = sum(len(r["bad"]) + len(r["clean"]) for r in rows)
    alarms = sum(bool(r["clean"]) for r in rows)
    return dict(
        cases=size,
        hits=hits,
        misses=size - hits,
        alarms=alarms,
        predictions=predictions,
        extra=predictions - hits,
        precision=hits / predictions if predictions else None,
        recall=hits / size if size else None,
        f1=2 * hits / (size + predictions) if size + predictions else None,
        falsePositive=alarms / size if size else None,
        ms=round(sum(r["ms"] for r in rows), 3),
    )


def run():
    cases = load()
    results = [measure(case) for case in cases]
    return dict(
        pin=PIN,
        rules=languages.VERSION,
        calls=0,
        rows=results,
        summary=summarize(results),
        languages={
            name: summarize([r for r in results if r["language"] == name])
            for name in sorted({c["language"] for c in cases})
        },
        labels=dict(Counter(c["rule"] for c in cases)),
    )


def validate(report):
    cases = load()
    if report["pin"] != PIN or [r["id"] for r in report["rows"]] != [
        c["id"] for c in cases
    ]:
        raise ValueError("Suite or case order mismatch.")
    for c, r in zip(cases, report["rows"]):
        hit = {k: c[k] for k in ("path", "line", "rule")} in r["bad"]
        if r["language"] != c["language"] or hit != r["hit"]:
            raise ValueError("Case score mismatch.")
    groups = {
        k: summarize([r for r in report["rows"] if r["language"] == k])
        for k in {c["language"] for c in cases}
    }
    if (
        groups != report["languages"]
        or report["labels"] != dict(Counter(c["rule"] for c in cases))
        or report["calls"] != 0
    ):
        raise ValueError("Recorded language breakdown or labels differ from the suite.")
    if summarize(report["rows"]) != report["summary"]:
        raise ValueError("Recorded totals differ from the observations.")
    return report


def recorded():
    baseline = validate(json.loads((BASE / "baseline.json").read_text(encoding="utf8")))
    current = validate(json.loads((BASE / "accuracy.json").read_text(encoding="utf8")))
    if current["rules"] != languages.VERSION:
        raise ValueError("Re-run the local benchmark after changing check versions.")
    return dict(cases=load(), baseline=baseline, current=current)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    report = run()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(report["rules"], report["summary"])
