"""Public GitHub snapshots. Never check out a working tree or extract an archive."""

import io
import re
import stat
import time
import zipfile
import zlib

import httpx

from .snapshot import scan_entries

LIMIT = 16 * 1024 * 1024


def slug(url):
    match = re.fullmatch(
        r"https://github\.com/([a-z0-9][a-z0-9-]{0,38})/([a-z0-9_.-]{1,104})/?",
        url.strip(),
        re.ASCII | re.IGNORECASE,
    )
    if not match:
        raise ValueError(
            "Use a public HTTPS link like https://github.com/owner/repo without a branch, token or query."
        )
    owner, name = match.groups()
    if name.lower().endswith(".git"):
        name = name[:-4]
    if not name.strip(".") or len(name) > 100 or owner.endswith("-"):
        raise ValueError("Invalid GitHub owner or repository name.")
    return owner + "/" + name


def download(repo, ref="HEAD"):
    deadline = time.monotonic() + 45
    body = io.BytesIO()
    try:
        with httpx.stream(
            "GET",
            "https://codeload.github.com/" + repo + "/zip/" + ref,
            headers={"Accept-Encoding": "identity"},
            timeout=12,
            follow_redirects=False,
            trust_env=False,
        ) as res:
            if res.status_code == 404:
                raise ValueError(
                    "Repository unavailable. Check the URL. For a private project, import a local checkout."
                )
            if (
                res.status_code != 200
                or res.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError(
                    "GitHub could not provide this archive. Check the URL and try again."
                )
            for chunk in res.iter_raw(chunk_size=65536):
                if time.monotonic() > deadline:
                    raise ValueError("GitHub download timed out. Try a local checkout.")
                if body.tell() + len(chunk) > LIMIT:
                    raise ValueError(
                        "GitHub archive exceeds 16 MiB. Import a smaller local subfolder."
                    )
                body.write(chunk)
    except httpx.HTTPError as exc:
        raise ValueError(
            "Unable to reach GitHub. Check the network and try again."
        ) from exc
    return body


def entries(archive):
    names = set()
    top = None
    total = 0
    if len(archive.infolist()) > 20000:
        raise ValueError("Too many files in this archive.")
    for member in archive.infolist():
        parts = member.filename.rstrip("/").split("/")
        if not top:
            top = parts[0]
        if (
            top != parts[0]
            or "\\" in member.filename
            or member.orig_filename != member.filename
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError("Unexpected archive layout.")
        if parts[-1] in {".gitignore", ".cybershellignore"} and stat.S_ISLNK(
            member.external_attr >> 16
        ):
            raise ValueError("Use plain files for repository ignore rules.")
        if member.is_dir() or stat.S_IFMT(member.external_attr >> 16) not in (
            0,
            stat.S_IFREG,
        ):
            continue
        total += member.file_size
        if total > 80 * 1024 * 1024:
            raise ValueError("Expanded archive exceeds 80 MiB.")
        rel = "/".join(parts[1:])
        if (
            not rel
            or rel in names
            or member.flag_bits & 1
            or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
        ):
            raise ValueError("Unsupported archive entry.")
        names.add(rel)
        yield rel, lambda item=member: archive.open(item)


def fetch(url):
    repo = slug(url)
    return unpack(repo, download(repo))


def at(repo, revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected a full commit ID.")
    _, sha, source = unpack(repo, download(repo, revision))
    if sha != revision:
        raise ValueError("Downloaded revision does not match the pull request.")
    return source


def unpack(repo, data):
    try:
        with zipfile.ZipFile(data) as archive:
            sha = archive.comment.decode("ascii", errors="replace")
            if not re.fullmatch("[0-9a-f]{40,64}", sha):
                raise ValueError("GitHub did not supply a commit ID.")
            return repo, sha, scan_entries(entries(archive))
    except (
        zipfile.BadZipFile,
        zlib.error,
        RuntimeError,
        EOFError,
        NotImplementedError,
    ) as exc:
        raise ValueError("The GitHub archive could not be read.") from exc
