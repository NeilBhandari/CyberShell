"""Allowlisted, source-free evidence shared by audits, PR review and CI."""

import io
import json
import platform
import re
import zipfile
from importlib.metadata import version

from . import issues, languages
from .explanations import LOCAL
from .snapshot import digest, redact, scope_id


def versions():
    return {
        "python": platform.python_version(),
        "rules": languages.VERSION,
        **{
            k: version(k)
            for k in ("tree-sitter", "tree-sitter-language-pack", "pathspec", "sqlglot")
        },
    }


def safe_path(path):
    return (
        path
        if redact(path) == path and re.fullmatch(r"[\w ./@+-]{1,230}", path)
        else "masked-" + digest(path)[:16]
    )


def finding(run, f, records):
    key = issues.key_for(run, f)
    decision = records.get(key, {})
    triage = issues.present(run, f, records)["triage"]
    title = f["title"]
    # Model text, captured output, advisory details and human notes can contain raw code.
    if f["origin"] != "Local checks" or not (
        title in LOCAL
        or title == "Duplicate object key"
        or title
        in {
            "JavaScript syntax error",
            "TypeScript syntax error",
            "CSS syntax error",
            "SCSS syntax error",
        }
        or title == languages.language(f["path"]) + " syntax error"
    ):
        title = (
            title
            if (
                f["origin"] == "TypeScript compiler"
                and re.fullmatch("TypeScript TS[0-9]+", title)
            )
            or (
                f["origin"] == "Java compiler"
                and re.fullmatch(r"Java compiler\.err\.[a-z0-9.]{1,100}", title)
            )
            else f["role"] + " observation"
        )
    return dict(
        id=key,
        rule=title,
        path=safe_path(f["path"]),
        line=f["line"],
        severity=f["severity"],
        status=f["status"],
        decision=triage["state"],
        expires=triage["expires"],
        history=[
            {k: d.get(k) for k in ("action", "at", "expires", "audit", "via")}
            for d in decision.get("history", [])
        ],
    )


def audit(run, records):
    return dict(
        schema=1,
        kind="audit",
        **(
            {
                "checkedImports": {
                    safe_path(p): v for p, v in run["checkedImports"].items()
                }
            }
            if run.get("checkedImports")
            else {}
        ),
        audit=run["id"],
        mode=run["mode"],
        state=run["state"],
        revision=run.get("revision"),
        scope=scope_id(run["hashes"]),
        tools=run.get("tools", {}),
        files=[
            dict(
                path=safe_path(p),
                sha256=h,
                check=run.get("coverage", {}).get(p, "Not recorded"),
            )
            for p, h in sorted(run["hashes"].items())
        ],
        findings=[finding(run, f, records) for f in run["findings"]],
        tests=[
            dict(
                name=t["name"],
                state=t["state"],
                suite=t.get("suiteDigest"),
                cases=[
                    dict(id=k, outcome=v["outcome"])
                    for k, v in t.get("cases", {}).items()
                ],
            )
            for t in run["tests"]
        ],
        models=[
            {
                k: redact(str(u[k]))[:140]
                for k in ("provider", "model", "reportedModel", "effort", "cliVersion")
                if u.get(k)
            }
            for u in run.get("usage", [])
        ],
        parentAudit=run.get("fix", {}).get("audit"),
        decisions=[
            dict(
                id=run.get("fix", {}).get("issueKey")
                or next(
                    (
                        issues.key_for(run, f)
                        for f in run["findings"]
                        if f.get("id") == p["id"]
                    ),
                    p["id"],
                ),
                path=safe_path(p["path"]),
                beforeHash=p.get("beforeHash"),
                afterHash=p.get("afterHash"),
                state=p["state"],
                comparison=p.get("comparison"),
            )
            for p in run.get("patches", [])
        ],
        keptTests=[s["id"] for s in run.get("retained", [])],
        skipped=run.get("architecture", {}).get("skipped", 0),
    )


def bundle(data):
    lines = [
        "# CyberShell · " + data["kind"],
        "",
        f"Result · **{data['state']}**",
        "",
        "Source, free-text notes, test logs, parameters and diffs omitted. Relative file names are included.",
        "",
        "## Tools",
        *[f"- {k} · {v}" for k, v in data["tools"].items()],
    ]
    if "blockAt" in data:
        label = "New findings" if data["kind"] == "comparison" else "Findings"
        lines[2] = f"Result · **{data.get('decision', data['state'])}**"
        lines[3:3] = [
            "",
            f"{label} · {data['blockAt']} or above blocks this check · {data['blocking']} blocking · {data['warnings']} below threshold",
        ]
    views = [data] if data["kind"] == "audit" else [data["base"], data["head"]]
    if len(views) == 2:
        lines.extend(
            [
                "",
                "## Changes",
                *data.get("limitations", []),
                *[f"- {k} · {len(v)}" for k, v in data["groups"].items()],
            ]
        )
    for index, view in enumerate(views):
        lines.extend(
            [
                "",
                "## "
                + (["Base", "Head"][index] if len(views) == 2 else view["mode"])
                + " · "
                + (view["revision"] or view["scope"]),
                f"{len(view['files'])} files · {view['skipped']} skipped · {len(view['findings'])} findings",
                "",
            ]
        )
        for decision in view.get("decisions", []):
            lines.append(
                f"- Patch · {decision['id']} · {decision['state']} · {decision['path']}"
            )
        for item in view["findings"]:
            lines.append(
                f"- {item['severity']} · {item['rule']} · {item['path']}:{item['line']} · {item['status']} · {item['decision']} · {item['id']}"
            )
        lines.extend(
            [
                "",
                "### Tests",
                *(
                    [
                        f"- {t['name']} · {t['state']} · {len(t['cases'])} cases"
                        for t in view["tests"]
                    ]
                    or ["No tests recorded."]
                ),
            ]
        )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("report.md", "\n".join(lines) + "\n")
        archive.writestr("evidence.json", json.dumps(data, indent=2, sort_keys=True))
    return out.getvalue()
