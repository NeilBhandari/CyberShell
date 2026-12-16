"""Compare source without checking it out, running project code or calling models."""

import json
import re
import time

import httpx

from . import delivery, evidence, github, issues, languages, semantics
from .engine import merge
from .snapshot import checked, digest, scope_id


def quick(source, revision=None):
    files, hashes, summary = source
    findings = []
    truncated = False
    checks = {}
    masked = summary.get("maskedChecks", {})
    index = semantics.Project(files, summary.get("literalModules", ()))
    for path, src in sorted(files.items()):
        checks[path] = languages.coverage(path)
        items, ok = checked(path, src, masked, comparison=True)
        items += index.check(path)
        if path in index.incomplete:
            truncated = True
            checks[path] = "Python checks incomplete"
        if not ok:
            truncated = True
            checks[path] = languages.incomplete(items)
        if len(items) > 50 or len(findings) + len(items) > 200:
            truncated = True
        for item in items[:50]:
            if len(findings) < 200:
                merge(findings, item)
    run = dict(
        id=scope_id(hashes)[:12],
        project="comparison",
        mode="Quick",
        revision=revision,
        state="Partial" if truncated else "Completed",
        hashes=hashes,
        architecture=summary,
        coverage=checks,
        checkedImports=index.references,
        findings=findings,
        tests=[],
        tools=evidence.versions(),
    )
    issues.identify(run, files, comparison=True)
    return evidence.audit(run, {})


SEVERITIES = ("Low", "Medium", "High", "Critical")


def gate(findings, threshold):
    levels = SEVERITIES[SEVERITIES.index(threshold) :]
    blocking = sum(item["severity"] in levels for item in findings)
    return dict(blockAt=threshold, blocking=blocking, warnings=len(findings) - blocking)


def compare(before, after, threshold="High"):
    old, new = ({f["id"]: f for f in x["findings"]} for x in (before, after))
    paths = {f["path"] for f in after["files"]}
    lost_imports = {
        p
        for p, links in before.get("checkedImports", {}).items()
        if semantics.lost_binding(links, after.get("checkedImports", {}).get(p, {}))
    }
    groups = {"new": [], "persistent": [], "resolved": [], "unconfirmed": []}
    for key in new:
        groups["persistent" if key in old else "new"].append(key)
    for key in old.keys() - new.keys():
        certain = (
            old[key]["path"] in paths - lost_imports and after["state"] == "Completed"
        )
        groups["resolved" if certain else "unconfirmed"].append(key)
    for group in groups.values():
        group.sort()
    stale = (
        any(v["state"] != "Completed" for v in (before, after)) or groups["unconfirmed"]
    )
    prior = {f["path"]: f["sha256"] for f in before["files"]}
    lost = len(prior.keys() - paths)
    checked = sum(
        1
        for f in after["files"]
        if prior.get(f["path"]) != f["sha256"]
        and f["check"] != "Masking only"
        and not f["check"].startswith(("Parser unavailable", "SQL checks incomplete"))
    )
    reasons = []
    if lost_imports:
        reasons.append("A previously checked Python call can no longer be verified.")
    if not checked:
        reasons.append("No changed file received a syntax or dependency check.")
    if lost:
        reasons.append(f"{lost} previously eligible files are missing or excluded.")
    if stale:
        reasons.append("At least one check or prior finding is unconfirmed.")
    if after["skipped"] > before["skipped"]:
        reasons.append("More files were skipped in the proposed revision.")
    decision = gate([new[k] for k in groups["new"]], threshold)
    return dict(
        kind="comparison",
        schema=1,
        tools=after["tools"],
        base=before,
        head=after,
        groups=groups,
        limitations=reasons,
        changedChecked=checked,
        **decision,
        state="Blocked"
        if decision["blocking"]
        else "Inconclusive"
        if reasons
        else "Passed",
    )


def metadata(repo, route):
    try:
        with httpx.stream(
            "GET",
            "https://api.github.com/repos/" + repo + "/" + route,
            headers={"Accept-Encoding": "identity"},
            follow_redirects=False,
            timeout=15,
            trust_env=False,
        ) as res:
            res.raise_for_status()
            data = bytearray()
            start = time.monotonic()
            for chunk in res.iter_raw(65536):
                if len(data) + len(chunk) > 4_000_000 or time.monotonic() - start > 35:
                    raise ValueError()
                data.extend(chunk)
            return json.loads(data)
    except (httpx.HTTPError, ValueError, RecursionError) as exc:
        raise ValueError(
            "Could not read public pull request metadata. Check the URL, size and GitHub rate limit."
        ) from exc


def revisions(repo, number):
    obj = metadata(repo, "pulls/" + number)
    try:
        base, head = obj["base"]["sha"], obj["head"]["sha"]
        if obj["state"] == "open" and all(
            re.fullmatch("[a-f0-9]{40}", v) for v in (base, head)
        ):
            return base, head
    except (TypeError, KeyError):
        pass
    raise ValueError("Choose an open public pull request with available commits.")


def review(url, threshold="High"):
    m = re.fullmatch(
        r"(https://github\.com/[^/]+/[^/]+)/pull/([1-9][0-9]{0,8})/?", url.strip()
    )
    if not m:
        raise ValueError("Paste a public GitHub pull request URL ending in /pull/123.")
    repo = github.slug(m[1])
    number = m[2]
    base, head = revisions(repo, number)
    try:
        common = metadata(repo, "compare/" + base + "..." + head + "?per_page=1")[
            "merge_base_commit"
        ]["sha"]
        if not re.fullmatch("[a-f0-9]{40}", common):
            raise KeyError()
    except (KeyError, TypeError) as exc:
        raise ValueError("GitHub did not return the common ancestor.") from exc
    result = compare(
        quick(github.at(repo, common), common),
        quick(github.at(repo, head), head),
        threshold,
    )
    counts = " · ".join(f"{len(v)} {k}" for k, v in result["groups"].items())
    post = f"CyberShell Quick · **{result['state']}**\n\n{counts}\n\nCompared {common} to {head}. Only eligible files checked. No project tests or AI reviews ran. New findings at {threshold} or above block this check. {result['blocking']} blocking, {result['warnings']} below threshold."
    if result["limitations"]:
        post += "\n\n" + " ".join(result["limitations"])
    result.update(repo=repo, number=number, target=base, comment=post)
    result["reviewId"] = digest(json.dumps(result, sort_keys=True))
    return result


def publish(result, confirmation):
    repo, number = result["repo"], result["number"]
    if confirmation != repo + "#" + number:
        raise ValueError("Type the exact repository and pull request number.")
    if revisions(repo, number) != (result["target"], result["head"]["revision"]):
        raise ValueError("The pull request changed. Review the new commits first.")
    delivery.gh(
        repo,
        "issues/" + number + "/comments",
        {"body": result["comment"]},
        git_api=False,
    )
