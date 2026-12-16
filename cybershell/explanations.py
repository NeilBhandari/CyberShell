"""Short finding descriptions shared by the dashboard and Markdown export."""

import re

from .rules import EXPLANATIONS

LOCAL = {
    **EXPLANATIONS,
    "Duplicate object key": "One key has two values. A reader can silently drop the first one.",
    "Mutable default argument": "Python creates the default once, so later calls reuse it.",
    "Duplicate dictionary key": "A dictionary keeps only the last value assigned to each key.",
    "Python syntax error": "Python can’t run the file because it can’t read this statement.",
    "Unpinned requirement": "The installer can choose a different version each time.",
    "Invalid JSON": "The file breaks a formatting rule that JSON readers expect.",
    "Sensitive-looking assignment redacted": "CyberShell hid a possible secret. It may be a placeholder.",
}


def explanation(finding):
    """Older audits have no explanation. Use their saved evidence without another model call."""
    if (
        finding["origin"] == "Local checks"
        and finding["title"].endswith(" syntax error")
        and finding["title"] != "Python syntax error"
    ):
        return (
            "The parser couldn’t read this code. Check the syntax and language version."
        )
    if finding["origin"] == "Trivy import":
        return "Trivy matched this package version to a published advisory."
    if finding["origin"] == "Local checks" and finding["title"] in LOCAL:
        return LOCAL[finding["title"]]
    text = " ".join(finding.get("explanation", "").split())
    if text and "[REDACTED]" not in text:
        first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
        if len(first) <= 80:
            return first
    evidence = finding["evidence"]
    # Common patterns in older specialist findings.
    if "at or above" in evidence.lower() and re.search(r"\s>\s", evidence):
        return "The rule includes the exact cutoff, but the code skips it."
    if "dictionary" in evidence.lower() and re.search(
        r'"([^"]{1,40})":.*"\1":', evidence
    ):
        return "Both entries use the same name, so the second replaces the first."
    if "no assertions for" in evidence.lower():
        return "These tests can pass even if the untested functions break."
    for field in ("impact", "evidence", "title"):
        sentence = re.split(
            r"(?<=[.!?])\s+", " ".join(finding[field].split()), maxsplit=1
        )[0]
        if sentence and len(sentence) <= 80 and "[REDACTED]" not in sentence:
            return sentence
    return "This behavior needs a closer look at the cited line."
