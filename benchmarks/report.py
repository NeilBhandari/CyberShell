"""Combine matched, completed trials and render portable evaluation reports."""

import json
from pathlib import Path

from cybershell.evaluation import BASE, FIXTURES, MODES, labels, pinned, ratio

APPROACH = {"Quick": "Local checks", "Solo": "Luna alone", "Standard": "Multi-agent"}


def totals(rows):
    def count(name):
        return sum(r["metrics"][name] for r in rows)

    hits = count("hits")
    predictions = count("predictions")
    targets = count("targets")
    metered = [
        u["input_tokens"] + u["output_tokens"]
        for r in rows
        for u in r["usage"]
        if u.get("input_tokens") is not None and u.get("output_tokens") is not None
    ]
    return dict(
        hits=hits,
        targets=targets,
        predictions=predictions,
        false=count("false"),
        precision=ratio(hits, predictions),
        recall=ratio(hits, targets),
        falsePositive=ratio(count("false"), count("lines") - targets),
        verifiedRate=ratio(count("verified"), predictions),
        verified=count("verified"),
        calls=sum(r["calls"] for r in rows),
        seconds=round(sum(r["duration"] for r in rows), 3),
        tokens=sum(metered) if metered else None,
        measured=len(metered),
        resumes=count("resumes"),
        filteredCalls=count("filteredCalls"),
    )


def assemble(cohort, controls):
    pins = json.loads((BASE / "manifest.json").read_text(encoding="utf8"))
    projects = {
        key: {
            "name": slug,
            "labels": labels(key),
            "fingerprint": pinned(key, pins[slug]),
        }
        for key, slug in FIXTURES.items()
        if key in cohort["projects"]
    }
    if not projects:
        raise ValueError("No benchmark repositories selected.")
    seen = set()
    for row in cohort["trials"]:
        key, mode = row["project"], row["mode"]
        if key not in projects or (key, mode) in seen or mode not in MODES:
            raise ValueError("Invalid or duplicate benchmark trial.")
        seen.add((key, mode))
        if row["state"] == "Completed":
            expected = pinned(key, row["hashes"])
            if row["metrics"]["fingerprint"] != expected:
                raise ValueError("Snapshot changed between scoring and reporting.")
            row["totals"] = totals([row])
    overall = {}
    for mode in MODES:
        matched = [
            r
            for r in cohort["trials"]
            if r["state"] == "Completed" and r["mode"] == mode
        ]
        if len(matched) == len(projects):
            overall[mode] = totals(matched)
    return {
        **cohort,
        "schema": 1,
        "projects": projects,
        "overall": overall,
        "controls": controls,
    }


def pct(value):
    return "—" if value is None else f"{value:.1%}"


def table_line(label, m):
    tokens = m["tokens"]
    used = (
        "—"
        if tokens is None
        else f"{tokens:,}" + (" (partial)" if m["measured"] < m["calls"] else "")
    )
    return (
        f"| {label} | {m['hits']}/{m['targets']} | {m['false']} | {pct(m['precision'])} | "
        f"{pct(m['recall'])} | {pct(m['falsePositive'])} | {pct(m['verifiedRate'])} | "
        f"{m['seconds']:.3f} | {m['calls']} | {used} | {m['resumes']} | {m['filteredCalls']} |"
    )


def markdown(report):
    controls = report["controls"]
    headings = [
        "| Approach | Hits | Off label | Precision | Recall | FP rate | Verified | Seconds | Calls | Tokens | Resumes | Filtered |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    rows = report["trials"]
    output = [
        "# CyberShell evaluation",
        "",
        f"Started {report['started']} · {len(report['projects'])} repositories",
        "",
        "## Combined results",
        "",
        "Only approaches that completed every selected repository appear here. Counts are pooled across repositories.",
        "",
        *headings,
    ]
    output.extend(table_line(APPROACH[k], v) for k, v in report["overall"].items())
    output.extend(
        [
            "",
            "Exact file and line matches count once. Rejected and unlocated findings are excluded. "
            "Precision measures the fraction of reported locations matching a label. Recall measures the fraction of labels found. "
            "FP rate uses all unlabeled lines, including blank lines. Verified counts locations confirmed by a local rule. "
            "A dash means there was no measurement or no denominator.",
            "",
            "Resumes count user interventions after an audit starts. Filtered counts model requests with withheld input. "
            "Tokens sum reported input and output. A filtered request need not represent a violation.",
            "",
        ]
    )
    agents = [r for r in rows if r["mode"] != "Quick"]
    if agents:
        calls = [u for r in agents for u in r["usage"]]
        versions = (
            ", ".join(sorted({u["cliVersion"] for u in calls if u.get("cliVersion")}))
            or "unreported"
        )
        output.append(
            f"Requested GPT-6 Luna at low effort through Codex CLI ({versions}). "
            f"{sum(bool(u.get('reportedModel')) for u in calls)} of {len(calls)} responses reported model identity. "
            "One trial per approach and repository cannot establish general superiority."
        )
    for key, project in report["projects"].items():
        trials = [r for r in rows if r["project"] == key]
        output.extend(
            [
                "",
                "## " + project["name"],
                "",
                f"Input fingerprint `{project['fingerprint']}`",
                "",
                *headings,
            ]
        )
        for r in trials:
            if r["state"] == "Completed":
                output.append(table_line(APPROACH[r["mode"]], totals([r])))
        output.append("")
        for r in trials:
            if r["state"] != "Completed":
                output.append(
                    f"- {r['mode']} · {r['state']} · {r['calls']} attempts · {r['error'] or 'See JSON for limitations.'}"
                )
        for path, line, title in project["labels"]:
            found = ", ".join(
                APPROACH[r["mode"]]
                for r in trials
                if r["state"] == "Completed" and [path, line] in r["metrics"]["matched"]
            )
            output.append(
                f"- `{path}:{line}` · {title} · {found or 'No completed approach matched'}"
            )
        for r in trials:
            extra = r["metrics"].get("offLabel", [])
            if extra:
                output.append(
                    "- "
                    + r["mode"]
                    + " off label · "
                    + ", ".join(f"`{path}:{n}`" for path, n in extra)
                )
    output.extend(
        [
            "",
            "## Independent controls",
            "",
            "These checks use fixed examples and the application's policy and regression checks. The edits were written by hand. "
            "The detection trials never apply fixes. No model repair rate is inferred.",
            "",
        ]
    )
    for item in controls["boundaries"]:
        output.append(f"- {item['check']} · {'Passed' if item['passed'] else 'Failed'}")
    for edit in [dict(controls["baseline"], name="Original"), *controls["edits"]]:
        output.append(
            f"- {edit['name']} · {edit['passed']}/{len(edit['cases'])} SQL tests passed"
            + (
                " · Regression in " + ", ".join(edit["regressions"])
                if edit.get("regressions")
                else ""
            )
        )
    output.extend(
        [
            "",
            f"Successful edits {pct(controls['successRate'])} · Regression frequency {pct(controls['regressionRate'])} · "
            f"Post-edit test pass rate {pct(controls['testPassRate'])}",
            "",
            "TICKET-001 is a fictional advisory for a fixture-only dependency. No packages were installed or checked against a live advisory feed.",
            "",
        ]
    )
    return "\n".join(output)


def write(path, content):
    if path:
        file = Path(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf8")
