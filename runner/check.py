"""Container-only pytest entry point. Emit bounded case evidence separately from captured logs."""

import json
import os
import sys

import pytest


class Cases:
    def __init__(self, output="/tmp/cases.json"):
        self.output = output
        self.items = {}
        self.invalid = False

    def pytest_runtest_logreport(self, report):
        name = report.nodeid
        if len(name) > 300 or (len(self.items) >= 500 and name not in self.items):
            self.invalid = True
            return
        if report.when == "call" or not report.passed:
            if name in self.items:
                self.invalid = True
            self.items[name] = report.outcome

    def pytest_sessionfinish(self, session, exitstatus):
        if (
            not self.invalid
            and len(self.items) == session.testscollected
            and exitstatus in (0, 1)
        ):
            with open(self.output, "w", encoding="utf8") as out:
                json.dump(self.items, out)


if __name__ == "__main__":
    sys.path.insert(0, os.getcwd())
    sys.exit(
        pytest.main(["-q", "--tb=short", "-p", "no:cacheprovider"], plugins=[Cases()])
    )
