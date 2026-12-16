"""Fixed benchmark inputs and a post-run scorer. Labels never enter model context."""

import json

from .models import ROOT
from .snapshot import scope_id

BASE = ROOT / "benchmarks"
FIXTURES = {
    "sample": "orbit-api",
    "sample-tickets": "ticket-desk",
    "sample-ledger": "ledger",
}
MODES = ("Quick", "Solo", "Standard")


def fixture(project):
    if project not in FIXTURES:
        raise ValueError("Choose a bundled benchmark repository.")
    name = FIXTURES[project]
    return dict(id=project, name=name, path=str(BASE / name), sample=True)


def pinned(project, hashes):
    expected = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))[
        FIXTURES[project]
    ]
    if hashes != expected:
        raise ValueError(
            "Benchmark files changed. Restore the bundled fixture before scoring."
        )
    return scope_id(hashes)


def labels(project):
    return json.loads((BASE / "labels.json").read_text(encoding="utf-8"))[
        FIXTURES[project]
    ]


def ratio(n, d):
    return n / d if d else None


def score(run, files):
    expected = labels(run["project"])
    target = {(path, line) for path, line, _ in expected}
    universe = {
        (path, n)
        for path, text in files.items()
        for n in range(1, len(text.splitlines()) + 1)
    }
    if not target or len(target) != len(expected) or not target <= universe:
        raise ValueError(
            "Benchmark labels must refer to distinct lines in this fixture."
        )
    predicted = set()
    verified = set()
    for item in run["findings"]:
        if item["status"] == "Rejected" or item.get("unlocated"):
            continue
        line = (item["path"], item["line"])
        if line not in universe:
            raise ValueError("Benchmark prediction outside the measured source.")
        predicted.add(line)
        if item["status"] == "Verified":
            verified.add(line)
    hits = len(target & predicted)
    extras = sorted(predicted - target)
    return {
        "hits": hits,
        "false": len(extras),
        "targets": len(target),
        "predictions": len(predicted),
        "verified": len(verified),
        "lines": len(universe),
        "precision": ratio(hits, len(predicted)),
        "recall": ratio(hits, len(target)),
        "falsePositive": ratio(len(extras), len(universe - target)),
        "verifiedRate": ratio(len(verified), len(predicted)),
        "matched": [[p, n] for p, n in sorted(target & predicted)],
        "offLabel": [[p, n] for p, n in extras],
        "fingerprint": scope_id(run["hashes"]),
        "resumes": sum(e["message"] == "Audit resumed" for e in run["events"]),
        "filteredCalls": sum(
            e["message"].endswith("withheld sensitive or instruction-like text")
            for e in run["events"]
        ),
    }
