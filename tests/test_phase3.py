"""Public surface tested with controlled files. No outbound writes or model calls."""

import io
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cybershell import ci, compare, delivery, engine, github, languages, retained, tools
from cybershell.api import application
from cybershell.snapshot import analyze, digest, redact, scan_entries, snapshot

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path):
    with TestClient(
        application(tmp_path / "app.sqlite"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as c:
        yield c


def project(client, root):
    return client.post(
        "/api/projects", json=dict(path=str(root), authorized=True)
    ).json()["id"]


def audit(client, p, **opts):
    key = client.post("/api/audits", json=dict(project=p, mode="Quick", **opts)).json()[
        "id"
    ]
    client.get(f"/api/audits/{key}/events")
    return client.app.state.db.get("run", key)


def source(files):
    return scan_entries(
        [(p, lambda v=v: io.BytesIO(v.encode())) for p, v in files.items()]
    )


@pytest.mark.parametrize(
    "path,good,bad",
    [
        ("app.go", "package main\nfunc main() {}\n", "package main\nfunc main( {\n"),
        ("mod.rs", "fn main() {}", "fn main( {}"),
        ("a.ts", "const x: number = 2;", "const x: = ;"),
        ("b.tsx", 'const x = useState<import("./api").Scope>();', "const x = <div>;"),
        ("file.js", "let x = 3;", "let = ;"),
        ("thing.cs", "class Thing {}", "class Thing {"),
        ("thing.java", "class Thing {}", "class Thing {"),
        ("thing.cpp", "int main() {}", "int main( {"),
        ("config.yaml", "items: [1, 2]", "items: [1, 2"),
        ("config.toml", "x = 3", "x = [3"),
        ("mod.sh", "echo ok", "if true; then"),
        ("test.rb", "def ok; end", "def ok("),
        ("test.lua", "function f() end", "function f("),
        ("view.php", "<?php echo 1;", "<?php echo ;"),
        ("data.xml", "<project/>", "<project>"),
    ],
)
def test_language(path, good, bad):
    assert analyze(path, good) == []
    item = analyze(path, bad)[0]
    assert item["line"] >= 1 and item["status"] == "Needs review"
    assert item["title"].endswith("syntax error")


def test_offline_grammars():
    for lang in set(languages.GRAMMARS.values()) | {
        g for g, _ in languages.NAMES.values()
    }:
        assert languages.get_parser(lang).parse(b" ").root_node is not None
    assert not analyze("api.h", "#pragma once\nnamespace foo { class A {}; }")
    assert [i["title"] for i in analyze("view.tsx", 'const x = {a:1,"a":2};')] == [
        "Duplicate object key"
    ]
    assert not analyze("view.tsx", "const x = {a:1}, y={a:2};")


@pytest.mark.parametrize(
    "value",
    [
        "<password>SENTINEL_DUMMY_VALUE</password>",
        "<ApiKey>\nSENTINEL_DUMMY_VALUE\n</ApiKey>",
        "ENV PASSWORD SENTINEL_DUMMY_VALUE",
        "password = <<EOF\nSENTINEL_DUMMY_VALUE\nEOF",
        "$password = @'\nSENTINEL_DUMMY_VALUE\n'@",
        "secret: |\n  SENTINEL_DUMMY_VALUE\nok: true",
    ],
)
def test_masking(value):
    clean = redact(value)
    assert "SENTINEL_DUMMY_VALUE" not in clean and value.count("\n") == clean.count(
        "\n"
    )


def test_failure_is_local(monkeypatch, client, tmp_path):
    root = tmp_path / "language"
    root.mkdir()
    (root / "masked.ts").write_text('const password = "hidden_value";')
    (root / "a.js").write_text("let x = 2;")
    (root / "other.py").write_text("def a(x=[]): pass")
    (root / ".cybershellignore").write_text("bad/\n")
    (root / "bad").mkdir()
    (root / "bad" / ".gitignore").write_bytes(b"\xff")

    def unavailable(lang):
        raise ValueError()

    monkeypatch.setattr(languages, "get_parser", unavailable)
    job = audit(client, project(client, root))
    assert job["state"] == "Partial"
    assert all("unavailable" in job["coverage"][p] for p in ["masked.ts", "a.js"])
    assert any(f["title"] == "Mutable default argument" for f in job["findings"])


def test_evidence_has_no_source_or_notes(client):
    db = client.app.state.db
    run = db.all("run")[0]
    f = run["findings"][0]
    f["evidence"] = "SENTINEL"
    run.update(
        generated="SENTINEL",
        tests=[
            dict(
                name="Baseline",
                summary="SENTINEL",
                state="Failed",
                cases={"123": dict(name="SENTINEL", outcome="failed")},
            )
        ],
    )
    db.put("run", run["id"], run)
    db.put(
        "issue",
        f["issueKey"],
        dict(
            id=f["issueKey"],
            state="Acknowledged",
            history=[dict(action="Acknowledge", reason="SENTINEL", at=6)],
        ),
    )
    data = client.get(f"/api/audits/{run['id']}/evidence").content
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert set(z.namelist()) == {"evidence.json", "report.md"}
        assert all(b"SENTINEL" not in z.read(p) for p in z.namelist())
        payload = json.loads(z.read("evidence.json"))
        assert payload["tools"]["python"] and payload["files"][0]["sha256"]
        assert payload["findings"][0]["history"][0]["action"] == "Acknowledge"
        assert payload["tests"][0]["cases"] == [dict(id="123", outcome="failed")]


def test_ci_and_review(client, tmp_path, monkeypatch):
    base = tmp_path / "base"
    head = tmp_path / "head"
    base.mkdir()
    head.mkdir()
    for folder in (base, head):
        (folder / "shared.py").write_text("def shared(x=[]): pass\n")
    (base / "a.py").write_text("def old(x=[]): pass")
    (head / "a.py").write_text("def old(x=None): pass")
    (head / "a.ts").write_text("let x: = ;")
    path = tmp_path / "ci.zip"
    assert ci.main([str(head), "--base", str(base), "--output", str(path)]) == 1
    with zipfile.ZipFile(path) as z:
        check = json.loads(z.read("evidence.json"))
        assert {k: len(v) for k, v in check["groups"].items()} == dict(
            new=1, persistent=1, resolved=1, unconfirmed=0
        )
    refs = ["a" * 40, "b" * 40]
    posts = []
    monkeypatch.setattr(compare, "revisions", lambda *a: tuple(refs))
    monkeypatch.setattr(
        compare, "metadata", lambda *a: dict(merge_base_commit=dict(sha="c" * 40))
    )
    monkeypatch.setattr(
        github, "at", lambda repo, sha: snapshot(base if sha == "c" * 40 else head)
    )
    monkeypatch.setattr(delivery, "gh", lambda *a, **kw: posts.append((a, kw)))
    req = dict(authorized=True, url="https://github.com/org/app/pull/42")
    assert (
        client.post("/api/pulls", json={**req, "url": req["url"] + "?oops"}).status_code
        == 400
    )
    result = client.post("/api/pulls", json=req).json()
    assert (
        result["state"] == "Blocked"
        and result["base"]["revision"] == "c" * 40
        and not posts
    )
    gate = "/api/pulls/" + result["reviewId"]
    assert client.get(gate + "/evidence").content.startswith(b"PK")
    url = gate + "/publish"
    ack = dict(approved=True, confirm="org/app#42")
    assert client.post(url, json={"confirm": "org/app#42"}).status_code == 422
    assert client.post(url, json={**ack, "confirm": "other"}).status_code == 409
    refs[1] = "d" * 40
    assert client.post(url, json=ack).status_code == 409 and not posts
    refs[1] = "b" * 40
    client.post("/api/pulls", json=req)
    assert client.post(url, json=ack).is_success
    assert posts == [
        (
            ("org/app", "issues/42/comments", {"body": result["comment"]}),
            dict(git_api=False),
        )
    ]
    assert client.post(url, json=ack).status_code == 409
    (head / "a.ts").write_text("const a=1")
    assert (
        ci.main(
            [str(head), "--base", str(base), "--output", str(tmp_path / "pass.zip")]
        )
        == 0
    )
    (head / "shared.py").unlink()
    assert (
        ci.main(
            [str(head), "--base", str(base), "--output", str(tmp_path / "unknown.zip")]
        )
        == 2
    )


def test_git_revision(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.comment = b"a" * 40
        z.writestr("test/app.ts", "let n = 1")
    monkeypatch.setattr(github, "download", lambda *a: buf)
    with pytest.raises(ValueError):
        github.at("org/name", "b" * 40)
    assert "app.ts" in github.at("org/name", "a" * 40)[0]


def test_reproducer_is_separate_and_must_run(client, monkeypatch):
    db = client.app.state.db
    run = db.all("run")[0]
    run["generated"] = "def test_limit(): assert 1+2==3"
    run["generatedTests"] = True
    run["tests"] = [
        dict(
            generatedDigest=digest(run["generated"]),
            state="Failed",
            cases={
                "1": dict(
                    name="test_cybershell_generated.py::test_limit", outcome="failed"
                )
            },
        )
    ]
    db.put("run", run["id"], run)
    url = "/api/audits/" + run["id"] + "/keep"
    note = dict(input="1 + 2", expected="3")
    assert client.post(url, json=note).status_code == 422
    saved = client.post(url, json=dict(**note, approved=True)).json()
    assert saved["observed"] == "Failed"
    assert client.post(url, json=dict(**note, approved=True)).status_code == 409
    name = retained.filename(saved)
    assert (
        client.post(
            "/api/audits",
            json=dict(project="sample", mode="Quick", savedTests=[saved["id"]]),
        ).status_code
        == 400
    )

    def execute(files, gen, stop):
        assert files[name] == run["generated"] and not gen
        return dict(
            state="Passed",
            summary="",
            cases={digest(name): dict(name=name + "::test_limit", outcome="passed")},
        )

    monkeypatch.setattr(engine, "run_tests", execute)
    opts = dict(tests=True, savedTests=[saved["id"]])
    assert not audit(client, "sample")["retained"]
    assert audit(client, "sample", **opts)["state"] == "Completed"
    monkeypatch.setattr(
        engine, "run_tests", lambda *a: dict(state="Passed", summary="", cases={})
    )
    assert audit(client, "sample", **opts)["state"] == "Inconclusive"
    remove = "/api/projects/sample/saved-tests/" + saved["id"] + "/remove"
    assert client.post(remove, json=dict(confirm=True)).is_success
    assert not retained.saved(db, "sample")


def test_web_adapter(client, monkeypatch, tmp_path):
    root = tmp_path / "web"
    root.mkdir()
    (root / "src.ts").write_text("let x:string = 1;")
    p = project(client, root)

    def execute(files, gen, stop, web):
        assert web == "types"
        sample = dict(
            complete=True,
            typescript="5.9.3",
            node="24.15.0",
            diagnostics=[dict(path="src.ts", line=1, code=2322)],
            checked=["src.ts"],
            cases={"TypeScript compiler": "failed"},
        )
        return tools.web_result(json.dumps(sample).encode(), 0, web, files)

    monkeypatch.setattr(engine, "run_tests", execute)
    result = audit(client, p, webCheck="types")
    assert result["tests"][0]["state"] == "Failed"
    assert result["findings"][0]["title"] == "TypeScript TS2322"
    assert "compiler" in result["coverage"]["src.ts"]
    assert tools.web_result(b"{}", 0, "both", {})["state"] == "Inconclusive"


@pytest.mark.skipif(
    not shutil.which("node") or not (ROOT / "web/node_modules/typescript").exists(),
    reason="Install bundled web dependencies for TypeScript proof",
)
def test_real_compiler_and_project_fixture(tmp_path):
    def run(folder, mode):
        # Only this repository's trusted compiler and the test files below run on the host.
        raw = subprocess.check_output(
            ["node", str(ROOT / "runner/web/check.cjs"), mode], cwd=folder, timeout=60
        )
        return (
            tools.web_result(raw, 0, mode, {"plus.ts": ""})
            if folder == tmp_path
            else json.loads(raw)
        )

    check = run(ROOT / "web", "types")
    assert (
        check["complete"]
        and not check["diagnostics"]
        and "src/main.tsx" in check["checked"]
    ), check
    (tmp_path / "plus.test.ts").write_text(
        "import {test} from 'node:test'; import assert from 'node:assert/strict'; import {plus} from './plus.ts'; test('one',()=>assert.equal(plus(1),2));"
    )
    (tmp_path / "plus.ts").write_text(
        "export function plus(n:number):number{return 'oops'}"
    )
    before = run(tmp_path, "both")
    assert before["state"] == "Failed" and before["counts"]["failed"] == 2
    (tmp_path / "plus.ts").write_text(
        "export function plus(n:number):number{return n+1}"
    )
    assert tools.compare_tests(before, run(tmp_path, "both")) == "Passed"
    (tmp_path / "plus.test.ts").write_text(
        "import {describe} from 'node:test';describe('empty',()=>{});"
    )
    assert run(tmp_path, "tests")["state"] == "Inconclusive"
    (tmp_path / "plus.ts").rename(tmp_path / "plus.d.ts")
    assert run(tmp_path, "types")["state"] == "Inconclusive"


@pytest.mark.skipif(
    os.getenv("CYBERSHELL_TEST_WEB") != "1", reason="Build cybershell-web:2 first"
)
def test_web_container():
    source = {
        "a.ts": "export const n:number=1;",
        "a.test.ts": "import {test} from 'node:test';import assert from 'node:assert';import {n} from './a.ts';test('n',()=>assert.equal(n,1));",
    }
    result = tools.run_tests(source, "", lambda: False, web="both")
    assert result["state"] == "Passed" and result["counts"]["passed"] == 2, result


@pytest.mark.parametrize(
    "head",
    [
        {"app.ts": "a" * 200001},
        {"app.ts": "const x=1;", ".cybershellignore": "app.ts\n"},
        {"app.ts": "const x=0;", "doc.md": "Changed"},
    ],
)
def test_comparison_needs_changed_file_coverage(head):
    before = compare.quick(source({"main.py": "n=0", "app.ts": "const x=0;"}))
    after = compare.quick(source({"main.py": "n=0", **head}))
    result = compare.compare(before, after)
    assert result["state"] == "Inconclusive" and result["limitations"]


def test_saved_case_ids_include_parameters_and_reject_substitution():
    def output(name):
        return tools.parse_tests(
            b"\nCYBERSHELL_CASES\n" + json.dumps({name: "passed"}).encode(), 0
        )

    old = output("test_cybershell_generated.py::test_amount[10]")
    t = dict(id="a", expectedCases=[next(iter(old["cases"].values()))["caseKey"]])
    for param, state in [(10, "Passed"), (11, "Inconclusive")]:
        current = output(f"test_cybershell_saved_a.py::test_amount[{param}]")
        assert retained.validate(current, [t])["state"] == state


def test_saved_failure_logs_not_shared(client, monkeypatch):
    db = client.app.state.db
    saved = dict(id="saved", source="def test_private(): assert 'LOCAL_CANARY' == '1'")
    db.put("suites", "sample", [saved])

    class Recorder:
        def __init__(self):
            self.seen = {}

        def invoke(self, role, context, config, stop):
            self.seen[role] = context
            if role == "Orchestrator":
                return dict(strategy="test", agents=["QA"]), {}
            if role == "QA":
                return dict(findings=[], pytest_code=""), {}
            if role == "Verification":
                return dict(
                    decisions=[
                        dict(id=f["id"], decision="supported", reason="ok")
                        for f in context["findings"]
                    ]
                ), {}
            raise AssertionError(role)

    mock = Recorder()

    def run(files, generated, stop):
        assert retained.filename(saved) in files
        return dict(
            state="Failed",
            summary="LOCAL_CANARY",
            counts={"failed": 1},
            cases={
                "a": dict(
                    name=retained.filename(saved) + "::test_private", outcome="failed"
                )
            },
        )

    monkeypatch.setattr(engine, "run_tests", run)
    r = engine.create(
        db,
        engine.Audit(project="sample", tests=True, consent=True, savedTests=["saved"]),
    )
    engine.Engine(db, r, runtime=mock).execute()
    assert "Verification" in mock.seen and "LOCAL_CANARY" not in json.dumps(mock.seen)
    assert mock.seen["Verification"]["tests"][0]["counts"]["failed"] == 1


def test_duplicate_keys_in_configs():
    assert analyze("data.json", '{"n":1,"n":2}')[0]["title"] == "Duplicate object key"
    assert analyze("settings.yaml", "a:\n  jobs: 1\n  jobs: 2\n")[0]["line"] == 3
    assert not analyze("settings.yaml", "a:\n  jobs: 1\nb:\n  jobs: 2\n")


def test_same_sha_upgrades_database(client, monkeypatch):
    data = {"name": "https://github.com/demo/app"}
    monkeypatch.setattr(
        github,
        "fetch",
        lambda url: ("demo/app", "a" * 40, source({"app.rs": "fn main(){}"})),
    )
    db = client.app.state.db
    db.put(
        "project",
        "test",
        dict(
            id="test",
            name="demo/app",
            github=True,
            revision="a" * 40,
            filtered=True,
            archive="test." + "a" * 40,
        ),
    )
    result = client.post(
        "/api/projects/github", json=dict(url=data["name"], authorized=True)
    ).json()
    assert result["id"] == "test"
    assert db.get("project", "test")["parserVersion"] == languages.VERSION
    assert client.get("/api/projects/test/scope").json()["paths"] == ["app.rs"]


@pytest.mark.parametrize("ext", ["html", "svelte", "vue", "astro"])
def test_embedded_scripts(ext):
    assert not analyze(
        "view." + ext, '<script type="application/json">{"x":0}</script>'
    )
    items = analyze("view." + ext, '<script lang="ts">\nconst x:number = ;\n</script>')
    assert (
        items[0]["title"] == "TypeScript syntax error"
        and items[0]["line"] == 2
        and items[0]["status"] == "Needs review"
    )
