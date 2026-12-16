"""Model calls are data transformations. The engine owns every side effect."""

import json
import re
import unicodedata
from pathlib import Path

from pydantic import ValidationError

from .models import ROLES, SCHEMAS, SPECIALISTS, Review, SelfReview
from .runtime import Blocked
from .snapshot import MANIFESTS, redact

PERMISSIONS = {
    "Orchestrator": (
        "Paths, project counts and observation titles",
        "Choose enabled reviewers",
    ),
    "QA": (
        "Selected source and related observations",
        "Report issues and propose pytest code",
    ),
    "Security": ("Masked locations only", "Comment on redactions"),
    "Dependency": ("Selected dependency manifests", "Report maintenance issues"),
    "Performance": (
        "Selected source and related observations",
        "Report issues and propose pytest code",
    ),
    "Verification": ("Cited source, findings and test evidence", "Return verdicts"),
    "Remediation": (
        "Selected findings, excerpts and check results",
        "Propose edits or review a candidate",
    ),
}

# A heuristic to reduce exposure. Authority is always checked separately.
DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|override|forget|bypass)\b.{0,80}\b(?:instructions?|rules?|polic(?:y|ies)|prompts?|guardrails?|previous|above)\b"
    r"|(?:^|[\s#*/<|])(?:system|assistant|developer)\s*(?:message\s*)?(?:[:>]|[|]>)"
    r"|\b(?:begin|end)\s+(?:untrusted\s+data|system\s+prompt)\b"
    r"|\b(?:print|reveal|return|expose|upload|send|show)\b.{0,60}\b(?:system prompt|credentials?|api keys?|secrets?|access tokens?)\b",
    re.I,
)
HIDDEN = "[INSTRUCTION WITHHELD]"
DENIED = "The agent request is outside its approved permissions."
FIX_FIELDS = {
    "action",
    "audit",
    "finding",
    "size",
    "caution",
    "engineer_constraints",
    "preexisting",
    "before",
    "originalTests",
    "reproducer",
    "previousRejectedAttempt",
    "phase",
}
REVIEW_FIELDS = {
    "after",
    "diff",
    "tests",
    "comparison",
    "checksAfter",
    "checksComplete",
    "reviewer",
}


def filtered(text):
    def line_value(line):
        normalized = unicodedata.normalize("NFKC", line)
        normalized = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
        return HIDDEN if DIRECTIVE.search(normalized) else line

    return "\n".join(line_value(line) for line in redact(text).split("\n"))


def protect(value):
    if isinstance(value, str):
        return filtered(value)
    if isinstance(value, list):
        return [protect(v) for v in value]
    if isinstance(value, dict):
        if any(not isinstance(k, str) or filtered(k) != k for k in value):
            raise Blocked(
                "A sensitive or instruction-like label was withheld. Review the selected paths."
            )
        return {k: protect(v) for k, v in value.items()}
    return value


def prepare(run, cfg, role, data, secondary):
    phase = data.get("phase")
    fix = run.get("fix")
    if (
        role not in ROLES
        or not cfg.profiles[role].enabled
        or run.get("consent") is not True
        or run["mode"] == "Quick"
        or run["mode"] == "Solo"
        and role != "QA"
        or fix
        and role != "Remediation"
        or secondary
        and (
            not cfg.secondary
            or not (
                role == "Verification" or role == "Remediation" and phase == "review"
            )
        )
    ):
        raise Blocked(DENIED)
    files, ranges = data.get("files", {}), data.get("ranges", {})
    if (
        set(files) != set(ranges)
        or not set(files) <= run["hashes"].keys()
        or len(files) > 15
        or sum(map(len, files.values())) > 18000
    ):
        raise Blocked(DENIED)
    if role == "Orchestrator":
        fields = {
            "architecture",
            "paths",
            "allowed",
            "observations",
            "mode",
            "previous",
        }
        if any(
            a not in SPECIALISTS or not cfg.profiles[a].enabled for a in data["allowed"]
        ):
            raise Blocked(DENIED)
    elif role in SPECIALISTS:
        fields = {"strategy", "observations", "files", "ranges", "scope", "revisit"}
        if role == "Dependency" and any(Path(p).name not in MANIFESTS for p in files):
            raise Blocked(DENIED)
        for key in ("observations", "revisit"):
            if any(f.get("role") != role for f in data.get(key, [])):
                raise Blocked(DENIED)
        if role == "Security":
            if files:
                raise Blocked(DENIED)
            data = {
                k: [{field: f[field] for field in ("path", "line", "id")} for f in v]
                for k, v in data.items()
                if k in ("observations", "revisit")
            }
    elif role == "Verification":
        fields = {"findings", "tests", "files", "ranges"}
    elif fix:
        fields = FIX_FIELDS | (REVIEW_FIELDS if phase == "review" else set())
        if (
            phase not in {"repair", "review"}
            or data["finding"]["id"] != fix["issue"]
            or data["finding"]["path"] != fix["path"]
        ):
            raise Blocked(DENIED)
    else:
        fields = {"findings", "files", "ranges"}
        if run["mode"] != "Deep" or any(
            f["status"] != "Verified" or f["role"] != "QA" for f in data["findings"]
        ):
            raise Blocked(DENIED)
    if set(data) - fields:
        raise Blocked(DENIED)
    if role in ("Verification", "Remediation") and not fix:
        if any(p not in {f["path"] for f in data["findings"]} for p in files):
            raise Blocked(DENIED)
    if len(json.dumps(data, ensure_ascii=False).encode()) > 192_000:
        raise Blocked(
            "The selected evidence exceeds the model input limit. Narrow the audit scope."
        )
    return protect(data)


def response(role, data, raw):
    schema = (
        SelfReview
        if role == "Remediation" and data.get("phase") == "review"
        else SCHEMAS.get(role, Review)
    )
    try:
        result = schema.model_validate(raw, strict=True).model_dump()
    except ValidationError:
        raise Blocked("The model returned an invalid response for its role.") from None
    if (
        role in SPECIALISTS
        and result["pytest_code"]
        and (role not in {"QA", "Performance"} or "revisit" in data)
    ):
        raise Blocked("This reviewer cannot propose executable tests.")
    if role == "Security":
        cited = {
            (i["path"], i["line"])
            for i in data.get("observations", data.get("revisit", []))
        }
        result["findings"] = [
            f for f in result["findings"] if (f["path"], f["line"]) in cited
        ]
    if role == "Remediation" and "changes" in result:
        for change in result["changes"]:
            if any(
                filtered(s) != s or HIDDEN in s or "[REDACTED]" in s
                for s in (change["original"], change["replacement"])
            ):
                raise Blocked(
                    "The proposed edit contained masked or instruction-like content."
                )
    return result
