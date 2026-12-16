"""Explicit one-time Docker setup. Build trusted runner files and test all three images."""

import io
import os
import subprocess
import sys
import tarfile

from .docker_runtime import IMAGES, local_command
from .installations import clean_env
from .models import ROOT

RECIPES = {
    "docker": ("runner/Dockerfile", "runner/check.py"),
    "javaDocker": ("runner/java/Dockerfile", "runner/java/Check.java"),
    "webDocker": (
        "runner/web/Dockerfile",
        "runner/web/check.cjs",
        "web/package.json",
        "web/package-lock.json",
    ),
}
CHECKS = (
    "tests/test_runner.py::test_container_collects_real_case_results",
    "tests/test_languages.py::test_java_container",
    "tests/test_phase3.py::test_web_container",
)


def context(key):
    output = io.BytesIO()
    # Docker also accepts plain Dockerfiles on stdin. Use gzip magic and a
    # regular first entry so it cannot mistake a PAX header for an instruction.
    with tarfile.open(fileobj=output, mode="w:gz", format=tarfile.USTAR_FORMAT) as tar:
        for name in RECIPES[key]:
            path = ROOT / name
            if not path.is_file() or path.resolve() != path:
                raise ValueError(
                    "Use the complete, unmodified CyberShell runner files."
                )
            target = (
                "Dockerfile"
                if path.name == "Dockerfile"
                else (name if key == "webDocker" else path.name)
            )
            content = path.read_bytes()
            member = tarfile.TarInfo(target)
            member.size = len(content)
            tar.addfile(member, io.BytesIO(content))
    return output.getvalue()


def setup():
    prefix, label = local_command()
    env = clean_env()
    server = subprocess.run(
        [*prefix, "version", "--format", "{{.Server.Os}}"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if server.returncode or server.stdout.strip() != "linux":
        raise ValueError("Start Docker with a Linux container engine, then try again.")
    for key, files in RECIPES.items():
        image = IMAGES[key]
        print(f"Building {image} on {label} from {files[0]}", flush=True)
        subprocess.run(
            [*prefix, "build", "--tag", image, "-"],
            input=context(key),
            cwd=ROOT,
            env=env,
            timeout=900,
            check=True,
        )
    print("Checking pytest, Java and TypeScript / Node in Docker", flush=True)
    env.update(
        CYBERSHELL_TEST_DOCKER="1", CYBERSHELL_TEST_JAVA="1", CYBERSHELL_TEST_WEB="1"
    )
    if os.environ.get("CYBERSHELL_DOCKER_WSL"):
        env["CYBERSHELL_DOCKER_WSL"] = os.environ["CYBERSHELL_DOCKER_WSL"]
    subprocess.run(
        [sys.executable, "-m", "pytest", "-v", *CHECKS],
        cwd=ROOT,
        env=env,
        check=True,
        timeout=600,
    )


if __name__ == "__main__":
    try:
        setup()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Runner setup incomplete. {exc}")
    print("All three Docker checks passed. Refresh CyberShell Settings.")
