"""Use one Docker endpoint for status, isolated checks and cancellation."""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .installations import clean_env

IMAGES = {
    "docker": "cybershell-py:2",
    "javaDocker": "cybershell-java:1",
    "webDocker": "cybershell-web:2",
}
DISTRO = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
WINDOWS = os.name == "nt"


def desktop_cli():
    """New Desktop installations may not be on the running server's PATH yet."""
    if WINDOWS:
        for var, folder in (
            ("USERPROFILE", "AppData/Local/Programs/DockerDesktop"),
            ("ProgramFiles", "Docker/Docker"),
        ):
            root = os.environ.get(var)
            if root and Path(root).is_absolute():
                binary = Path(root) / folder / "resources/bin/docker.exe"
                if binary.is_file():
                    return str(binary)
    return None


def command():
    distro = os.environ.get("CYBERSHELL_DOCKER_WSL", "")
    if distro:
        if not WINDOWS or not DISTRO.fullmatch(distro):
            raise ValueError("Choose a valid WSL distribution on Windows.")
        wsl = Path(os.environ["SystemRoot"]) / "System32" / "wsl.exe"
        if not wsl.is_file():
            raise ValueError("The Windows WSL launcher could not be found.")
        return [
            str(wsl),
            "--distribution",
            distro,
            "--cd",
            "/",
            "--exec",
            "docker",
        ], "WSL · " + distro
    native = shutil.which("docker") or desktop_cli()
    if not native:
        if WINDOWS:
            raise ValueError(
                "Docker CLI not found on the Windows PATH. For Docker in Ubuntu, launch with .\\start.ps1 -DockerWsl Ubuntu."
            )
        raise ValueError("Docker CLI not found on the server PATH.")
    return [native], "Windows" if WINDOWS else "Local"


def pin_local(prefix, check):
    """Validate the selected endpoint, then pin that exact socket on each CLI call."""
    inspect = check(
        *prefix, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    )
    address = inspect.stdout.strip()
    if inspect.returncode or not re.fullmatch(
        r"(?:unix:///(?!/)[^\\\x00-\x1f]+|npipe:////\./pipe/[a-zA-Z0-9_.-]+)", address
    ):
        raise ValueError(
            "Select a local Docker context with a Unix socket or a Windows named pipe."
        )
    return [*prefix, "--host", address]


def local_command():
    prefix, label = command()
    with tempfile.TemporaryDirectory() as tmp:

        def check(*args):
            return subprocess.run(
                args,
                cwd=tmp,
                env=clean_env(),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf8",
                errors="replace",
                timeout=10,
            )

        try:
            return pin_local(prefix, check), label
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Could not check the selected Docker context.") from exc


def probe(check):
    state = {k: False for k in IMAGES}
    state["dockerConnected"] = False
    try:
        prefix, label = command()
        state["dockerTarget"] = label
        client = check(*prefix, "--version")
        if client.returncode or "docker version" not in client.stdout.lower():
            state["dockerStatus"] = (
                "Could not run the Docker CLI in "
                + label
                + ". Check access and the selected installation."
            )
            return state
        prefix = pin_local(prefix, check)
        server = check(*prefix, "version", "--format", "{{.Server.Os}}")
        if server.returncode:
            state["dockerStatus"] = (
                "Docker CLI found. The engine is unreachable or access was denied."
            )
            return state
        if server.stdout.strip().lower() != "linux":
            state["dockerStatus"] = "CyberShell requires a Linux container engine."
            return state
        state["dockerConnected"] = True
        for key, image in IMAGES.items():
            state[key] = (
                check(
                    *prefix, "image", "inspect", "--format", "{{.Id}}", image
                ).returncode
                == 0
            )
        state["dockerStatus"] = "Linux engine connected"
    except ValueError as exc:
        state["dockerStatus"] = str(exc)
    except subprocess.TimeoutExpired:
        state["dockerStatus"] = "Docker check timed out. Check engine availability."
    except OSError:
        state["dockerStatus"] = "Could not start the configured Docker client."
    return state
