"""Run the real pytest evidence plugin on trusted fixtures only."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cybershell.tools import compare_tests, parse_tests, run_tests

GEN = "from sample import good\ndef test_edge(): assert good(2)\n"
BASE = {
    "sample.py": "def good(n): return n>2\n",
    "test_sample.py": "from sample import good\ndef test_normal(): assert good(3)\n",
}
EDIT = {**BASE, "sample.py": "def good(n): return n>=2\n"}


def test_pytest_evidence_plugin(tmp_path):
    root = Path(__file__).resolve().parents[1]

    def run(files):
        for path, src in files.items():
            (tmp_path / path).write_text(src)
        (tmp_path / "test_cybershell_generated.py").write_text(GEN)
        # This test runs fixed, hand-written fixtures only, never project inputs.
        cmd = 'import sys,pytest;sys.path.insert(0,sys.argv[1]);from runner.check import Cases;sys.exit(pytest.main(["-q"],plugins=[Cases("cases.json")]))'
        proc = subprocess.run(
            [sys.executable, "-B", "-c", cmd, str(root)],
            cwd=tmp_path,
            env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
            capture_output=True,
            timeout=20,
        )
        output = (tmp_path / "cases.json").read_bytes()
        (tmp_path / "cases.json").unlink()
        assert len(json.loads(output)) == 2
        return parse_tests(
            proc.stdout + b"\nCYBERSHELL_CASES\n" + output, proc.returncode, True
        )

    before = run(BASE)
    assert before["counts"] == {"passed": 1, "failed": 1}
    assert compare_tests(before, run(EDIT)) == "Passed"


@pytest.mark.skipif(
    os.environ.get("CYBERSHELL_TEST_DOCKER") != "1",
    reason="Build the version 2 Docker image to exercise its entrypoint",
)
def test_container_collects_real_case_results():
    before = run_tests(BASE, GEN, lambda: False)
    assert before["state"] == "Failed", before
    after = run_tests(EDIT, GEN, lambda: False)
    assert compare_tests(before, after) == "Passed", after
