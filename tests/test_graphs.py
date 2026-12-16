"""Local dependency resolution, audit scoping and checkpoint reconstruction."""

from fastapi.testclient import TestClient
from test_fixes import launch, stub
from test_phase1 import Reviewer, audit

from cybershell import graph
from cybershell.api import application


def edges(result):
    return {(e["source"], e["target"], e["line"]) for e in result["links"]}


def test_local_modules_and_cycles():
    result = graph.build(
        {
            "pkg/main.py": "from . import helper\nimport pkg.helper\nimport os",
            "pkg/helper.py": "from .main import main",
            "pkg/sub/x.py": "from .. import helper",
            "pkg/a.ts": "export {x} from './b.js';\nconst p=import('./folder');",
            "pkg/b.ts": "const x = require('./a');",
            "pkg/folder/index.jsx": "import '../styles.css';",
            "pkg/styles.css": "",
            "Client.java": "import org.demo.Cart;\nclass Client {}",
            "src/Cart.java": "package org.demo; class Cart {}",
            "src/Use.java": "import static org.demo.Cart.total; class Use {}",
        }
    )
    assert edges(result) == {
        ("pkg/main.py", "pkg/helper.py", 1),
        ("pkg/helper.py", "pkg/main.py", 1),
        ("pkg/sub/x.py", "pkg/helper.py", 1),
        ("pkg/a.ts", "pkg/b.ts", 1),
        ("pkg/a.ts", "pkg/folder/index.jsx", 2),
        ("pkg/b.ts", "pkg/a.ts", 1),
        ("pkg/folder/index.jsx", "pkg/styles.css", 1),
        ("Client.java", "src/Cart.java", 1),
        ("src/Use.java", "src/Cart.java", 1),
    }
    assert not result["truncated"]


def test_no_guessing_or_evaluation(monkeypatch):
    result = graph.build(
        {
            "src.js": "// import './a.js'\nimport './a'; import 'a'; require(name); import('../a.ts');",
            "a.js": "const hint=\"require('./a.ts')\";",
            "a.ts": "",
            "broken.ts": "import { ;",
            "main.py": "[REDACTED]\nfrom helper import value",
            "helper.py": "def bad(",
            "data.sql": "SELECT 1",
            "src/A.java": "package utils; class A {}",
            "dup/A.java": "package utils; class A {}",
            "Client.java": "import utils.A; class Client {}",
        }
    )
    assert edges(result) == {("main.py", "helper.py", 2)}
    assert {row["path"] for row in result["files"] if row.get("note")} == {
        "main.py",
        "helper.py",
        "broken.ts",
        "data.sql",
    }
    monkeypatch.setattr(graph, "MAX_LINKS", 1)
    capped = graph.build({"a.py": "import b,c", "b.py": "", "c.py": ""})
    assert (
        capped["truncated"] and len(capped["links"]) == 1 and len(capped["files"]) == 3
    )


def test_graph_snapshot_and_isolated_edit(tmp_path, monkeypatch):
    with TestClient(
        application(tmp_path / "local.sqlite"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as client:
        job = client.get("/api/state").json()["runs"][0]
        url = "/api/projects/sample/graph"
        data = client.get(url).json()
        assert edges(data) == {("test_basket.py", "basket.py", 1)}
        assert data["scope"] == job["scopeDigest"]
        assert client.get(url + "?audit=" + job["id"]).json()["matchesAudit"]
        assert (
            client.get(
                "/api/projects/sample-tickets/graph?audit=" + job["id"]
            ).status_code
            == 404
        )
        stub(monkeypatch)
        fixed = launch(client)
        candidate = client.get(url + "?audit=" + fixed["id"]).json()
        assert candidate["matchesAudit"] and candidate["scope"] != data["scope"]
        assert client.get(url).json() == data

        folder = tmp_path / "files"
        folder.mkdir()
        (folder / ".cybershellignore").write_text("hidden.py")
        (folder / "hidden.py").write_text("pass")
        (folder / "main.py").write_text('import hidden\nAPI_KEY="never-return-me"')
        key = client.post(
            "/api/projects", json={"path": str(folder), "authorized": True}
        ).json()["id"]
        run = client.post("/api/audits", json={"project": key, "mode": "Quick"}).json()
        client.get("/api/audits/" + run["id"] + "/events")
        endpoint = f"/api/projects/{key}/graph?audit=" + run["id"]
        result = client.get(endpoint)
        assert result.json()["matchesAudit"]
        assert "hidden" not in result.text and "never-return-me" not in result.text
        (folder / "main.py").write_text("changed = True")
        assert client.get(endpoint).json()["matchesAudit"] is False


def test_replay_is_sparse_and_bounded_to_audit_events(tmp_path):
    with TestClient(
        application(tmp_path / "local.sqlite"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as client:
        run = audit(client.app.state.db, Reviewer())
        assert run["state"] == "Completed"
        timeline = run["timeline"]
        assert len(timeline) == len(run["events"])
        seen = {}
        for index, frame in enumerate(timeline):
            assert frame["event"] == index
            assert frame["elapsed"] <= run["duration"]
            for key, step in frame["changes"].items():
                assert step.keys() <= {"state", "seconds", "attempts", "startedOffset"}
                assert seen.get(key) != step
                seen[key] = step
        assert seen.keys() == {t["name"] for t in run["tasks"]}
        assert all(seen[t["name"]]["state"] == t["state"] for t in run["tasks"])
        assert any(
            f["changes"].get("QA", {}).get("state") == "Running" for f in timeline
        )
        assert timeline[-1]["usage"] == len(run["usage"]) > 0
        assert timeline[-1]["findings"] == len(run["findings"])
        assert {run["findingTasks"][f["id"]] for f in run["findings"]} == {
            "Local checks",
            "QA",
        }
        compact = client.get("/api/state?compact=true").json()["runs"][0]
        assert "timeline" not in compact and "findingTasks" not in compact
        full = client.get("/api/state?compact=true&focus=" + run["id"]).json()["runs"][
            0
        ]
        assert full["timeline"] == timeline
