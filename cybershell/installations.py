"""Discover trusted local CLIs independently of the launching application."""

import hashlib
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .models import ROOT


def clean_env():
    allowed = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "USERPROFILE",
        "HOME",
        "LOCALAPPDATA",
        "APPDATA",
        "TMP",
        "TEMP",
        "TMPDIR",
        "LANG",
        "COMSPEC",
        "PROGRAMFILES",
        "SYSTEMDRIVE",
        "HOMEDRIVE",
        "HOMEPATH",
        "USERNAME",
        "USER",
        "XDG_RUNTIME_DIR",
        "CODEX_HOME",
    }
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


TOOLS = ("codex", "claude")
_LOCK = threading.Lock()
_cache = {}
_VERSION = re.compile(
    r"^(?:codex-cli\s+|claude(?: code)?\s+)?v?(\d{1,8}\.\d{1,8}\.\d{1,8}(?:-[\w.-]+)?(?:\+[\w.-]+)?)(?:\s+\(Claude Code\))?$",
    re.I,
)


def version_key(value):
    base, _, pre = value.split("+")[0].partition("-")
    parts = tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split("."))
    return (*map(int, base.split(".")), not pre, parts)


def windows_codex():
    """Current user's registered Store packages. No PowerShell or admin access."""
    import winreg

    key = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as packages:
            for i in range(winreg.QueryInfoKey(packages)[0]):
                try:
                    name = winreg.EnumKey(packages, i)
                    if name.startswith("OpenAI.Codex_") and name.endswith(
                        "__2p2nqsd0c76g0"
                    ):
                        with winreg.OpenKey(packages, name) as package:
                            root = winreg.QueryValueEx(package, "PackageRootFolder")[0]
                            yield Path(root) / "app/resources/codex.exe"
                except OSError:
                    continue
    except OSError:
        return


def candidates(tool):
    home = Path.home()
    win = os.name == "nt"
    exe = tool + (".exe" if win else "")
    if tool == "codex":
        if os.getenv("CODEX_APP_RUNTIME_CLI_PATH"):
            yield Path(os.environ["CODEX_APP_RUNTIME_CLI_PATH"]), "Desktop app"
        if win:
            for path in windows_codex():
                yield path, "Desktop app"
            yield home / "AppData/Local/Programs/OpenAI/Codex/bin" / exe, "Standalone"
            if os.getenv("LOCALAPPDATA"):
                yield (
                    Path(os.environ["LOCALAPPDATA"])
                    / "Programs/OpenAI/Codex/bin"
                    / exe,
                    "Standalone",
                )
        else:
            for apps in (Path("/Applications"), home / "Applications"):
                yield apps / "Codex.app/Contents/Resources/codex", "Desktop app"
        releases = home / ".codex/packages/standalone/releases"
        for build in releases.glob("*/bin/" + exe):
            if re.fullmatch(r"\d+\.\d+\.\d+-[\w.-]+", build.parent.parent.name):
                yield build, "Standalone"
    yield home / ".local/bin" / exe, "User install"
    if tool == "claude":
        yield home / ".claude/local" / exe, "User install"
        for build in (home / ".local/share/claude/versions").glob("*"):
            if re.fullmatch(r"\d+\.\d+\.\d+(?:\.exe)?", build.name):
                yield build, "User install"
    dirs = [Path(p.strip('"')) for p in os.get_exec_path() if p]
    if not win:
        for path in (
            home / ".npm-global/bin",
            Path("/opt/homebrew/bin"),
            Path("/usr/local/bin"),
            Path("/usr/bin"),
        ):
            yield (
                path / exe,
                "System" if not path.is_relative_to(home) else "User install",
            )
    # Probe the normal PATH winner and known package manager locations only.
    # Avoid running shadowed executables in unrelated project directories.
    if win and os.getenv("APPDATA"):
        dirs.insert(0, Path(os.environ["APPDATA"]) / "npm")
    found_path = False
    for directory in dirs:
        if not local_path(directory):
            continue
        npm = (
            win
            and os.getenv("APPDATA")
            and directory == Path(os.environ["APPDATA"]) / "npm"
        )
        if found_path and not npm:
            break
        if (directory / exe).is_file():
            yield directory / exe, "npm" if npm else "PATH"
            if not npm:
                found_path = True
        # Run the native npm payload directly. Never pass user data through cmd.exe.
        if win and (directory / (tool + ".cmd")).is_file():
            modules = directory / "node_modules"
            if tool == "codex":
                for pattern in (
                    f"{package}/vendor/{target}-pc-windows-msvc/codex/codex.exe"
                    for arch, target in (("x64", "x86_64"), ("arm64", "aarch64"))
                    for package in (
                        "@openai/codex",
                        f"@openai/codex-win32-{arch}",
                        f"@openai/codex/node_modules/@openai/codex-win32-{arch}",
                    )
                ):
                    yield modules / pattern, "npm"
            else:
                for arch in ("x64", "arm64"):
                    yield (
                        modules / f"@anthropic-ai/claude-code-win32-{arch}/claude.exe",
                        "npm",
                    )


def local_path(path):
    return path.is_absolute() and not str(path).startswith(("\\\\", "//"))


def probe(path):
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [str(path), "--version"],
            cwd=tmp,
            env=clean_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf8",
            errors="replace",
            timeout=4,
        )
    match = _VERSION.fullmatch(result.stdout[:256].strip())
    if not result.returncode and match:
        return match[1]


def _eligible(tool, excluded):
    if tool not in TOOLS:
        raise ValueError("Unknown CLI")
    override = os.getenv("CYBERSHELL_" + tool.upper() + "_CLI")
    paths = [(Path(override), "Override")] if override else candidates(tool)
    seen = set()
    for path, source in paths:
        try:
            if not local_path(path) or (
                os.name == "nt" and path.suffix.lower() != ".exe"
            ):
                continue
            if not path.is_file() or not os.access(path, os.X_OK):
                continue
            resolved = path.resolve(strict=True)
            if not local_path(resolved) or resolved in seen:
                continue
            if any(
                resolved.is_relative_to(root) or path.is_relative_to(root)
                for root in excluded
            ):
                continue
            if not override and (
                resolved.is_relative_to(ROOT) or resolved.parent == Path.cwd()
            ):
                continue
            seen.add(resolved)
            st = resolved.stat()
            signature = (st.st_mtime_ns, st.st_size, st.st_ino)
            yield resolved, source, signature
        except (OSError, ValueError, RuntimeError):
            continue


def signatures(tool, store):
    """Notice installation changes without running any CLI during workspace reads."""
    return sorted(
        (os.path.normcase(str(path)), signature)
        for path, _, signature in _eligible(tool, _excluded(store))
    )


def discover(tool, refresh=False, excluded=()):
    choices = []
    with _LOCK:
        for resolved, source, signature in _eligible(tool, excluded):
            try:
                old, stamp, version = _cache.get(resolved, (None, 0, None))
                if refresh or old != signature or time.monotonic() - stamp > 60:
                    version = probe(resolved)
                    _cache[resolved] = (signature, time.monotonic(), version)
                if version:
                    ident = hashlib.sha256(
                        (os.path.normcase(str(resolved)) + "\0" + version).encode()
                    ).hexdigest()
                    choices.append(
                        dict(
                            id=ident, path=str(resolved), source=source, version=version
                        )
                    )
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                continue
    return sorted(choices, key=lambda c: version_key(c["version"]), reverse=True)


def _excluded(store):
    return (
        [Path(p["path"]) for p in store.all("project") if p.get("path")]
        if store
        else []
    )


def inventory(tool, store=None, *, refresh=False):
    choices = discover(tool, refresh, _excluded(store))
    locked = bool(os.getenv("CYBERSHELL_" + tool.upper() + "_CLI"))
    pin = store.get("cli", tool, "") if store and not locked else ""
    selected = next((c for c in choices if not pin or c["id"] == pin), None)
    return dict(choices=choices, locked=locked, pin=pin, selected=selected)


def resolve(tool, store=None):
    info = inventory(tool, store)
    if chosen := info["selected"]:
        return chosen
    source = (
        "Invalid override"
        if info["locked"]
        else "Missing selection"
        if info["pin"]
        else "Not installed"
    )
    return dict(path=None, source=source, version="", id="")
