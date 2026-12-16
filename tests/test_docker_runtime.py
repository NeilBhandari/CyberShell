"""No real WSL distribution or engine is needed to exercise command selection."""

import subprocess
from types import SimpleNamespace

import pytest

from cybershell import docker_runtime as docker
from cybershell import tools


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.setattr(docker, "WINDOWS", True)
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("CYBERSHELL_DOCKER_WSL", raising=False)
    monkeypatch.setattr(docker.shutil, "which", lambda name: None)
    exe = tmp_path / "System32" / "wsl.exe"
    exe.parent.mkdir()
    exe.touch()
    return str(exe)


def result(text="", code=0):
    return SimpleNamespace(stdout=text, returncode=code)


def test_windows_reports_missing_cli_without_starting_wsl(windows):
    status = docker.probe(lambda *args: pytest.fail("Unexpected process"))
    assert "Windows PATH" in status["dockerStatus"] and not status["docker"]


@pytest.mark.parametrize(
    "bad",
    ["--help", "Ubuntu;other", "Ubuntu/other", "Ubuntu\nname", "Ubuntu --exec foo"],
)
def test_reject_distribution_options(windows, monkeypatch, bad):
    monkeypatch.setenv("CYBERSHELL_DOCKER_WSL", bad)
    assert (
        "valid WSL distribution"
        in docker.probe(lambda *args: pytest.fail())["dockerStatus"]
    )


def test_wsl_detection_and_readiness(windows, monkeypatch):
    monkeypatch.setenv("CYBERSHELL_DOCKER_WSL", "Ubuntu-24.04")
    prefix = [
        windows,
        "--distribution",
        "Ubuntu-24.04",
        "--cd",
        "/",
        "--exec",
        "docker",
    ]

    def check(*args):
        assert list(args[: len(prefix)]) == prefix
        tail = args[len(prefix) :]
        if tail[0] == "--version":
            return result("Docker version 28")
        if tail[0] == "context":
            return result("unix:///var/run/docker.sock")
        assert tail[:2] == ("--host", "unix:///var/run/docker.sock")
        tail = tail[2:]
        if tail[0] == "version":
            return result("linux\n")
        assert tail[:2] == ("image", "inspect")
        return result("sha256:stub", int(tail[-1] != "cybershell-java:1"))

    state = docker.probe(check)
    assert state["dockerTarget"] == "WSL · Ubuntu-24.04"
    assert state["javaDocker"] and not state["docker"] and not state["webDocker"]
    assert "connected" in state["dockerStatus"]


def test_engine_unavailable_separate_from_missing_images(monkeypatch):
    monkeypatch.setattr(docker, "command", lambda: (["docker"], "Local"))

    def stopped(*cmd):
        if "context" in cmd:
            return result("unix:///var/run/docker.sock")
        return result("Docker version 28") if "--version" in cmd else result("", 1)

    assert "unreachable" in docker.probe(stopped)["dockerStatus"]

    def hang(*args):
        raise subprocess.TimeoutExpired("docker", 12)

    assert "timed out" in docker.probe(hang)["dockerStatus"]


def test_wsl_runs_and_cancels_in_selected_distribution(windows, monkeypatch):
    monkeypatch.setenv("CYBERSHELL_DOCKER_WSL", "Ubuntu")
    calls = []

    class Process:
        def __init__(self, cmd, **kwargs):
            calls.append(cmd)
            assert kwargs["stdin"] == subprocess.PIPE and not kwargs.get("shell")

        def poll(self):
            return None

        def kill(self):
            pass

        def wait(self, timeout):
            pass

    monkeypatch.setattr(docker, "pin_local", lambda prefix, check: prefix)
    monkeypatch.setattr(tools.subprocess, "Popen", Process)
    monkeypatch.setattr(tools.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    with pytest.raises(InterruptedError):
        tools.run_tests({"A.java": "class A {}"}, "", lambda: True, java=True)
    start, stop = calls
    prefix = [windows, "--distribution", "Ubuntu", "--cd", "/", "--exec", "docker"]
    assert (
        start[:8] == prefix + ["run"]
        and "--network=none" in start
        and start[-1] == "cybershell-java:1"
    )
    assert stop == prefix + ["rm", "-f", start[start.index("--name") + 1]]
