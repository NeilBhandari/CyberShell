"""Conservative edits of single-line Python requirements."""

import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version


def requirement(line):
    return Requirement(re.split(r"\s+#", line, maxsplit=1)[0].strip())


def unpinned(line):
    try:
        req = requirement(line)
        return not req.url and not any(
            s.operator == "==" and "*" not in s.version for s in req.specifier
        )
    except ValueError:
        return False


def matches_dependency(line, name, version):
    try:
        req = requirement(line)
        return (
            canonicalize_name(req.name) == canonicalize_name(name)
            and not req.url
            and (
                not version
                or req.specifier.contains(Version(version), prereleases=True)
            )
        )
    except ValueError:
        return False


def version_allowed(version):
    try:
        Version(version)
        return bool(re.fullmatch(r"[vV]?\d[\w.!+-]{0,63}", version))
    except ValueError:
        return False


def pin_error(path, before, after, line, version):
    if Path(path).name != "requirements.txt" or not version_allowed(version):
        return "Only an exact reviewed Python requirement can be pinned automatically."
    old, new = before.splitlines(), after.splitlines()
    index = line - 1
    if (
        not 0 <= index < len(old)
        or len(old) != len(new)
        or old[:index] != new[:index]
        or old[index + 1 :] != new[index + 1 :]
        or before.endswith("\n") != after.endswith("\n")
    ):
        return "The edit must affect only the cited requirement."
    try:
        a, b = requirement(old[index]), requirement(new[index])
        if (
            a.url
            or b.url
            or canonicalize_name(a.name) != canonicalize_name(b.name)
            or a.extras != b.extras
            or a.marker != b.marker
        ):
            return "The package, extras and environment markers must stay the same."
        (pin,) = b.specifier
        if pin.operator != "==" or pin.version != version:
            return "The proposed pin does not match the reviewed version."
    except ValueError:
        return "Expected one valid requirement with the exact reviewed version."
    return ""
