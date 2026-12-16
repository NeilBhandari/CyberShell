"""Set up and start CyberShell from a source checkout or a prepared ZIP."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from cybershell.workspace import exclusive_workspace

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
DIST = WEB / "dist"
BUILD = DIST / ".build.json"
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
DEPS = VENV / ".cybershell-deps"


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def digest(paths, base):
    result = hashlib.sha256()
    for file in sorted(paths, key=lambda path: path.relative_to(base).as_posix()):
        if file.is_file():
            result.update(file.relative_to(base).as_posix().encode())
            result.update(b"\0")
            result.update(hashlib.sha256(file.read_bytes()).digest())
    return result.hexdigest()


def inputs():
    files = [
        WEB / name
        for name in (
            "index.html",
            "package.json",
            "package-lock.json",
            "tsconfig.json",
            "vite.config.js",
        )
    ]
    for folder in ("src", "public"):
        files.extend((WEB / folder).rglob("*"))
    return digest(files, WEB)


def assets():
    return digest((p for p in DIST.rglob("*") if p != BUILD), DIST)


def built():
    if not BUILD.is_file() or not (DIST / "index.html").is_file():
        return False
    try:
        return json.loads(BUILD.read_text(encoding="utf-8")) == {
            "inputs": inputs(),
            "assets": assets(),
        }
    except ValueError:
        return False


def build_web():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    node = shutil.which("node")
    if not node or not npm:
        raise RuntimeError(
            "Web build required. Install Node.js 24 with npm, or extract the prepared CyberShell-Release.zip."
        )
    version = subprocess.check_output([node, "--version"], text=True).strip()
    if tuple(map(int, version.lstrip("v").split(".")[:2])) < (22, 12):
        raise RuntimeError(
            f"Found Node.js {version}. Install Node.js 22.12+ or 24 to build the interface."
        )
    before = inputs()
    run(npm, "--prefix", "web", "ci", "--no-audit", "--no-fund")
    run(npm, "--prefix", "web", "run", "build")
    if before != inputs() or not (DIST / "index.html").is_file():
        raise RuntimeError(
            "Web sources changed during setup or build was incomplete. Run setup again."
        )
    BUILD.write_text(
        json.dumps({"inputs": before, "assets": assets()}), encoding="utf-8"
    )


def dependencies(check, refresh):
    requirements = ROOT / "requirements.txt"
    expected = digest([requirements], ROOT)
    current = (
        PYTHON.is_file() and DEPS.is_file() and DEPS.read_text().strip() == expected
    )
    if not current and check:
        raise RuntimeError(
            "Python setup is missing or out of date. Run python start.py --setup-only."
        )
    if not PYTHON.is_file():
        print("Creating .venv for CyberShell...", flush=True)
        run(sys.executable, "-m", "venv", VENV)
    if not current or refresh:
        DEPS.unlink(missing_ok=True)
        run(
            PYTHON,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-r",
            requirements,
        )
    if not current or refresh or check:
        run(PYTHON, "-m", "pip", "check")
        run(PYTHON, "-c", "import uvicorn, cybershell.api")
        if not check:
            DEPS.write_text(expected, encoding="utf-8")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="Verify the existing setup and run offline Quick checks",
    )
    mode.add_argument(
        "--setup-only",
        action="store_true",
        help="Prepare dependencies and the UI, then exit",
    )
    cli.add_argument(
        "--refresh", action="store_true", help="Recheck and install Python requirements"
    )
    cli.add_argument("--port", type=int, default=8717, help="Local port (default 8717)")
    cli.add_argument(
        "--open", action="store_true", help="Open your default browser after startup"
    )
    args = cli.parse_args(argv)
    if not (3, 12) <= sys.version_info[:2] <= (3, 14):
        cli.error("Use Python 3.12, 3.13 or 3.14.")
    if not 1 <= args.port <= 65535:
        cli.error("Choose a port from 1 to 65535.")
    if args.check and args.refresh:
        cli.error("--check cannot install packages. Run --refresh separately.")
    if args.check:
        dependencies(True, False)
        if not built():
            raise RuntimeError(
                "Web build missing or out of date. Run python start.py --setup-only."
            )
        run(PYTHON, "-m", "benchmarks.run")
        print("CyberShell is ready. All three offline Quick audits completed.")
        return
    with exclusive_workspace(ROOT / ".cybershell" / "setup"):
        if not built():
            build_web()
        dependencies(False, args.refresh)
    if args.setup_only:
        print("Setup complete. Run python start.py to open the server.")
        return
    command = [str(PYTHON), "-m", "cybershell", "--port", str(args.port)]
    if args.open:
        command.append("--open")
    if os.name != "nt":
        os.chdir(ROOT)
        os.execv(command[0], command)
    # Windows delivers Ctrl+C to both processes. Let the server finish
    # its checkpoints instead of subprocess.call killing it on interrupt.
    with subprocess.Popen(command, cwd=ROOT) as server:
        while True:
            try:
                raise SystemExit(server.wait())
            except KeyboardInterrupt:
                print("Waiting for CyberShell to shut down...", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"CyberShell setup failed. {exc}") from None
