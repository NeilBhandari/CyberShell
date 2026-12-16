"""Replay recorded decisions or run bounded, opt-in blind reviewer trials."""

import argparse
import json
from math import isfinite
from pathlib import Path

from cybershell.evaluation import FIXTURES, labels, pinned, ratio
from cybershell.models import ROOT

from .controls import controls
from .report import write
from .trials import trial

REVIEWERS = ("Verification", "Second opinion")
RECORDED = ROOT / "docs" / "evaluation-results.json"


def usage(rows, name=None, prices=None):
    calls = (
        sum(r["calls"] for r in rows)
        if not name
        else sum(u["name"] == name for r in rows for u in r["usage"])
    )
    meters = [u for r in rows for u in r["usage"] if not name or u["name"] == name]

    def count(key):
        if len(meters) != calls or any(
            type(u.get(key)) is not int or u[key] < 0 for u in meters
        ):
            return None
        return sum(u[key] for u in meters)

    inp, cached, out = (
        count(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens")
    )
    tokens = inp + out if inp is not None and out is not None else None
    estimate = None
    if prices is not None:
        if len(prices) != 3 or not all(isfinite(n) and 0 <= n <= 1e6 for n in prices):
            raise ValueError(
                "Use three non-negative finite USD prices per million tokens."
            )
        if tokens is not None and cached is not None and cached <= inp:
            estimate = round(
                ((inp - cached) * prices[0] + cached * prices[1] + out * prices[2])
                / 1e6,
                8,
            )
    durations = [
        r.get("taskSeconds", {}).get(name) if name else r["duration"] for r in rows
    ]
    return dict(
        seconds=round(sum(durations), 3)
        if durations and None not in durations
        else None,
        calls=calls,
        input=inp,
        cached=cached,
        output=out,
        tokens=tokens,
        usd=estimate,
        identified=sum(bool(u.get("reportedModel")) for u in meters),
    )


def score(expected, points):
    hits = len(expected & points)
    return dict(
        hits=hits,
        targets=len(expected),
        offLabel=len(points - expected),
        precision=ratio(hits, len(points)),
        recall=ratio(hits, len(expected)),
        f1=ratio(2 * hits, len(points) + len(expected)),
    )


def evaluate(rows, prices=None):
    targets = set()
    candidates = set()
    primary = set()
    combined = set()
    paired = disagree = 0
    seen = set()
    solo_seen = set()
    byProject = []
    matrix = {}
    complete = []
    solo = []
    for r in rows:
        if r["state"] != "Completed" or r["mode"] not in ("Standard", "Solo"):
            continue
        key = (r.get("round", 1), r["project"])
        pinned(r["project"], r["hashes"])
        if r["mode"] == "Solo":
            if key in solo_seen:
                raise ValueError("Duplicate Solo trial in this round.")
            solo_seen.add(key)
            solo.append(r)
            continue
        if key in seen:
            raise ValueError("Duplicate trial in this round.")
        seen.add(key)
        complete.append(r)
        truth = {(*key, p, n) for p, n, _ in labels(r["project"])}
        current = set()
        retained = set()
        joint = set()
        if "reviewTrace" in r:
            votes = r["reviewTrace"]
        else:
            # The bundled recording has a single verification and no follow-ups.
            # Only rejection can be reconstructed. Do not invent the other ballots.
            if any(
                u["name"].endswith("follow-up") or u["name"] == "Second opinion"
                for u in r["usage"]
            ):
                raise ValueError("Candidate evidence is missing from this trial.")
            votes = [
                dict(
                    path=f["path"],
                    line=f["line"],
                    primary="reject" if f["status"] == "Rejected" else "retained",
                    secondary=None,
                )
                for f in r["findings"]
            ]
        localPaired = localDisagree = 0
        for v in votes:
            point = (*key, v["path"], v["line"])
            current.add(point)
            a, b = v["primary"], v["secondary"]
            if a != "reject":
                retained.add(point)
            if a and b:
                localPaired += 1
                localDisagree += a != b
                matrix[a + " / " + b] = matrix.get(a + " / " + b, 0) + 1
            if a != "reject" or ("reviewTrace" in r and b != "reject"):
                joint.add(point)
        targets.update(truth)
        candidates.update(current)
        primary.update(retained)
        combined.update(joint)
        paired += localPaired
        disagree += localDisagree
        byProject.append(
            dict(
                project=key[1],
                name=FIXTURES[key[1]],
                round=key[0],
                before=score(truth, current),
                primary=score(truth, retained),
                consensus=score(truth, joint) if localPaired else None,
                paired=localPaired,
                disagree=localDisagree,
                splitVotes=[
                    v
                    for v in votes
                    if v["primary"]
                    and v["secondary"]
                    and v["primary"] != v["secondary"]
                ],
                calls=r["calls"],
                seconds=r["duration"],
            )
        )
    solo = [s for s in solo if (s.get("round", 1), s["project"]) in seen]
    soloTruth = set()
    soloPred = set()
    for s in solo:
        key = (s.get("round", 1), s["project"])
        soloTruth.update((*key, p, n) for p, n, _ in labels(s["project"]))
        soloPred.update(
            (*key, p, n) for p, n in s["metrics"]["matched"] + s["metrics"]["offLabel"]
        )
    final = combined if paired else primary
    overlap = final & soloPred
    paired_solo = bool(seen) and len(solo) == len(seen) and soloTruth == targets
    return dict(
        trials=len(complete),
        before=score(targets, candidates),
        primary=score(targets, primary),
        consensus=score(targets, combined) if paired else None,
        paired=paired,
        disagreements=disagree,
        disagreementRate=ratio(disagree, paired),
        matrix=matrix,
        projects=byProject,
        primaryImpact=dict(
            lost=len((candidates - primary) & targets),
            removed=len((candidates - primary) - targets),
        ),
        secondImpact=dict(
            rescued=len((combined - primary) & targets),
            restoredOffLabel=len((combined - primary) - targets),
        )
        if paired
        else None,
        calls=usage(complete, prices=prices),
        verification=usage(complete, REVIEWERS[0], prices),
        second=usage(complete, REVIEWERS[1], prices) if paired else None,
        solo=dict(
            score=score(soloTruth, soloPred),
            usage=usage(solo, prices=prices),
            common=len(overlap),
            onlySolo=len(soloPred - final),
            onlyTeam=len(final - soloPred),
            netHits=len(final & targets) - len(soloPred & targets),
        )
        if paired_solo
        else None,
        seconds=round(sum(r["duration"] for r in complete), 3),
        incomplete=[
            dict(project=r["project"], state=r["state"], mode=r["mode"])
            for r in rows
            if r["state"] != "Completed"
        ],
        totalUsage=usage([r for r in rows if r["mode"] != "Quick"], prices=prices),
    )


def replay():
    data = json.loads(RECORDED.read_text(encoding="utf8"))
    return dict(
        source="Recorded single reviewer",
        started=data["started"],
        rules="v4.1",
        result=evaluate(data["trials"]),
    )


def recorded():
    data = json.loads(
        (RECORDED.parent / "paired-review.json").read_text(encoding="utf8")
    )
    rows = data["rows"]
    if len(rows) != 2 * len(FIXTURES) or {(r["project"], r["mode"]) for r in rows} != {
        (k, m) for k in FIXTURES for m in ("Solo", "Standard")
    }:
        raise ValueError("Expected one completed pair per repository.")
    result = evaluate(rows)
    if result["incomplete"] or not result["paired"] or result != data["result"]:
        raise ValueError("Paired observations do not match recorded scores.")
    return dict(
        latest=dict(
            source=data["source"],
            rules=rows[0]["checkVersion"],
            result=result,
            rows=rows,
        ),
        historical=replay(),
    )


def run(output, rounds=1, prices=None, *, consent=False):
    if not consent or not 1 <= rounds <= 5:
        raise ValueError("Authorize one to five rounds on the three bundled samples.")
    if not all(x["passed"] for x in controls()["boundaries"]):
        raise ValueError("Benchmark checks failed before dispatch.")
    rows = []
    for index in range(1, rounds + 1):
        for key in FIXTURES:
            for mode in ("Solo", "Standard"):
                row = trial(key, mode, True, paired=mode == "Standard")
                row["round"] = index
                rows.append(row)
                payload = dict(
                    source="Blind paired trials",
                    rounds=rounds,
                    rates=prices,
                    rows=rows,
                    result=evaluate(rows, prices),
                )
                write(output, json.dumps(payload, indent=2) + "\n")
                print(index, key, mode, row["state"], row["calls"], flush=True)
                if row["state"] in ("Paused", "Cancelled"):
                    return payload
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-codex",
        action="store_true",
        help="Use up to 24 ChatGPT attempts per round",
    )
    parser.add_argument(
        "--original",
        action="store_true",
        help="Replay the v4.1 single-reviewer recording",
    )
    parser.add_argument("--rounds", type=int, choices=range(1, 6), default=1)
    parser.add_argument(
        "--rates",
        type=float,
        nargs=3,
        metavar=("INPUT", "CACHED", "OUTPUT"),
        help="Optional comparison prices in USD per million tokens, not an actual bill",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.with_codex:
        if args.original:
            parser.error("--original requires offline replay")
        if not args.output or args.output.exists():
            parser.error("Choose an unused output path for the trial record.")
        usage([], prices=args.rates)
        payload = run(args.output, args.rounds, args.rates, consent=True)
    else:
        if args.rounds != 1:
            parser.error("Multiple rounds require --with-codex")
        payload = replay() if args.original else recorded()["latest"]
        if args.rates:
            payload["result"] = evaluate(
                json.loads(RECORDED.read_text(encoding="utf8"))["trials"]
                if args.original
                else payload["rows"],
                args.rates,
            )
            payload["rates"] = args.rates
        if args.output:
            if args.output.exists():
                parser.error("Choose an unused output path.")
            write(args.output, json.dumps(payload, indent=2) + "\n")
    print(json.dumps(payload["result"], indent=2))
    if payload["result"]["incomplete"]:
        raise SystemExit(1)
