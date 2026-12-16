import gzip
import io
import subprocess
import tarfile

import pytest

from cybershell import docker_runtime
from cybershell import setup_runners as setup


@pytest.mark.parametrize(
    "host",
    [
        "tcp://localhost:1234",
        "ssh://example.invalid",
        "npipe:////remote/pipe/docker",
        "",
    ],
)
def test_local_docker_required(host):
    with pytest.raises(ValueError, match="local Docker"):
        docker_runtime.pin_local(
            ["docker"], lambda *a: subprocess.CompletedProcess(a, 0, host)
        )


@pytest.mark.parametrize(
    "host", ["npipe:////./pipe/dockerDesktopLinuxEngine", "unix:///var/run/docker.sock"]
)
def test_local_address_is_pinned(host):
    assert docker_runtime.pin_local(
        ["docker"], lambda *a: subprocess.CompletedProcess(a, 0, host + "\n")
    ) == ["docker", "--host", host]


def test_only_runner_files_are_passed_to_build(monkeypatch):
    expected = [
        {"Dockerfile", "check.py"},
        {"Dockerfile", "Check.java"},
        {
            "Dockerfile",
            "web/package.json",
            "web/package-lock.json",
            "runner/web/check.cjs",
        },
    ]
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if "build" in cmd:
            archive = gzip.decompress(kw["input"])
            assert archive.startswith(b"Dockerfile\0")
            assert archive[156:157] == tarfile.REGTYPE
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                assert set(tar.getnames()) == expected.pop(0)
                assert all(member.isfile() for member in tar.getmembers())
                assert tar.extractfile("Dockerfile").read().startswith(b"FROM ")
        if "pytest" in cmd:
            assert list(setup.CHECKS) == cmd[-3:]
            assert kw["env"]["CYBERSHELL_TEST_DOCKER"] == "1"
            assert kw["env"]["CYBERSHELL_TEST_JAVA"] == "1"
            assert kw["env"]["CYBERSHELL_TEST_WEB"] == "1"
        return subprocess.CompletedProcess(cmd, 0, "linux")

    monkeypatch.setattr(setup, "local_command", lambda: (["docker"], "fixture"))
    monkeypatch.setattr(setup.subprocess, "run", run)
    setup.setup()
    assert not expected and len(calls) == 5


def test_setup_does_not_build_or_claim_success_without_engine(monkeypatch):
    monkeypatch.setattr(setup, "local_command", lambda: (["docker"], "fixture"))

    def offline(cmd, **kw):
        assert "version" in cmd
        return subprocess.CompletedProcess(cmd, 1, "")

    monkeypatch.setattr(setup.subprocess, "run", offline)
    with pytest.raises(ValueError, match="Linux container"):
        setup.setup()
