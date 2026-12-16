"""Offline local checks, reviewer inputs, compiler fixtures and CI evidence."""

import io
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cybershell import compare, engine, javac, languages, rules, tools
from cybershell.api import application
from cybershell.explanations import explanation
from cybershell.fixes import size
from cybershell.runtime import Codex
from cybershell.snapshot import analyze, checked, scan_entries

ROOT = Path(__file__).resolve().parents[1]


def source(files):
    return scan_entries(
        [
            (path, lambda value=value: io.BytesIO(value.encode()))
            for path, value in files.items()
        ]
    )


@pytest.mark.parametrize(
    "path,bad,good,rule",
    [
        (
            "App.java",
            'if ("ok" == state) {}',
            'if ("ok".equals(state)) {}',
            rules.IDENTITY,
        ),
        (
            "App.java",
            "if (state.equals(null)) {}",
            "if (state==null) {}",
            rules.EQUALS_NULL,
        ),
        (
            "App.java",
            "var a = new java.math.BigDecimal(-0.1);",
            'var a = new java.math.BigDecimal("0.1");',
            rules.DECIMAL,
        ),
        ("App.java", "double n=-1/2;", "double n=1.0/2;", rules.TRUNCATION),
        ("App.java", "long n = -1L / 0L;", "long n = 0L / 5L;", rules.INTEGER_ZERO),
        ("App.java", "if (ok); save();", "if (ok) save();", rules.EMPTY_IF),
        ("a.c", "double a = 1/2;", "double a = 2/2;", rules.TRUNCATION),
        ("a.cpp", "int count = 3%0;", "int count = 3%2;", rules.INTEGER_ZERO),
        (
            "a.h",
            "namespace A { double a=1/2; }",
            "namespace A { double a=1.0/2; }",
            rules.TRUNCATION,
        ),
        (
            "a.cs",
            "class A { void F(){ if(x); run(); }}",
            "class A {void F(){ if(x) run(); }}",
            rules.EMPTY_IF,
        ),
        ("a.js", "if (Number.NaN !== x) {}", "if (!Number.isNaN(x)) {}", rules.NAN),
        ("a.mjs", "if (x == NaN) {}", "if (x === 'NaN') {}", rules.NAN),
        (
            "a.cjs",
            "if ((typeof x)===undefined) {}",
            "if (typeof x==='undefined') {}",
            rules.TYPEOF,
        ),
        (
            "a.jsx",
            "const x = <b>{'array' === typeof a}</b>;",
            "const x = <b>{Array.isArray(a)}</b>;",
            rules.TYPEOF,
        ),
        (
            "a.ts",
            "if (value === ([] as any[])) {}",
            "if (value.length===0) {}",
            rules.OBJECT,
        ),
        (
            "a.tsx",
            "const n = <b>{x !== {}}</b>;",
            "const n = <b>{x != null}</b>;",
            rules.OBJECT,
        ),
        (
            "a.mts",
            "xs?.forEach(async x=>save(x))",
            "xs.forEach(x=>save(x))",
            rules.FOREACH,
        ),
        (
            "a.cts",
            "new Promise(async function(done){done(2);});",
            "new Promise(done=>done(2));",
            rules.EXECUTOR,
        ),
        (
            "a.ts",
            "ids.map(parseInt as any);",
            "ids.map(x => parseInt(x,10));",
            rules.RADIX,
        ),
        ("a.js", "ids.map(Number.parseInt);", "ids.map(Number);", rules.RADIX),
        (
            "a.js",
            "const n=[2.5,10].sort();",
            "const n=[2.5,10].sort((a,b)=>a-b);",
            rules.SORT,
        ),
        ("a.js", "[-1,-10].toSorted();", "[1,2,3].sort();", rules.SORT),
        (
            "a.sql",
            "SELECT * FROM t WHERE x=NULL",
            "SELECT * FROM t WHERE x IS NULL",
            rules.NULL_COMPARISON,
        ),
        (
            "a.sql",
            "SELECT * FROM t WHERE NULL <> x",
            "SELECT * FROM t WHERE x IS NOT NULL",
            rules.NULL_COMPARISON,
        ),
        (
            "a.sql",
            "SELECT CASE WHEN (x=NULL AND y=2) THEN 1 END FROM t",
            "SELECT CASE WHEN x IS NULL THEN 1 END FROM t",
            rules.NULL_COMPARISON,
        ),
        (
            "a.sql",
            "SELECT * FROM t WHERE id NOT IN (1,NULL)",
            "SELECT * FROM t WHERE id NOT IN (1,2)",
            rules.NULL_LIST,
        ),
        (
            "a.sql",
            "SELECT COUNT(DISTINCT NULL) FROM t",
            "SELECT COUNT(*) FROM t",
            rules.NULL_COUNT,
        ),
        (
            "a.dml",
            "UPDATE t SET x=(SELECT y FROM b WHERE y=1);",
            "UPDATE t SET x=NULL WHERE id=1;",
            rules.UPDATE,
        ),
        (
            "a.psql",
            "DELETE FROM t USING (SELECT 1) v;",
            "DELETE FROM t USING v WHERE t.id=v.id;",
            rules.DELETE,
        ),
        (
            "a.pgsql",
            "UPDATE t SET x=2 FROM (SELECT 1) v;",
            "UPDATE t SET x=2 FROM v WHERE t.id=v.id;",
            rules.UPDATE,
        ),
        ("a.mysql", "DELETE FROM `table`;", "DELETE FROM t LIMIT 1;", rules.DELETE),
        (
            "a.tsql",
            "DELETE FROM [dbo].[Logs];",
            "DELETE TOP (10) FROM [dbo].[Logs];",
            rules.DELETE,
        ),
        (
            "a.tsql.sql",
            "UPDATE t SET x=1;",
            "UPDATE TOP (10) t SET a=NULL;",
            rules.UPDATE,
        ),
    ],
)
def test_rules(path, bad, good, rule):
    def inspect(s):
        if path.endswith(".java"):
            s = "class App { void f(String state) {" + s + "}}"
        return analyze(path, "\n" + s)

    (item,) = inspect(bad)
    assert item["title"] == rule.title and item["line"] == 2
    assert item["status"] == rule.status and item["severity"] == rule.severity
    assert all(item[k] for k in ("evidence", "impact", "fix"))
    assert explanation(item) == rule.explanation and len(explanation(item)) <= 90
    assert inspect(good) == []


@pytest.mark.parametrize("name", ["html", "svelte", "vue", "astro"])
def test_inline(name):
    items = analyze(
        "page." + name,
        '<script lang="ts">\n// items.map(parseInt);\nitems.map(parseInt);\n</script>',
    )
    assert [(i["title"], i["line"]) for i in items] == [(rules.RADIX.title, 3)]


@pytest.mark.parametrize(
    "ext",
    [
        "postgres",
        "mysql",
        "sqlite",
        "tsql",
        "oracle",
        "bigquery",
        "snowflake",
        "duckdb",
    ],
)
def test_sql_dialects(ext):
    path = "q." + ext + ".sql"
    assert languages.coverage(path).startswith(languages.sql_checks.LABELS[ext])
    (item,) = analyze(path, "SELECT COUNT(NULL) FROM orders;")
    assert item["title"] == rules.NULL_COUNT.title


def test_clean_files_and_statements():
    for path, src in {
        "a.sql": """SELECT 'DELETE FROM t; x = NULL' FROM test WHERE x IS NOT NULL;
            -- UPDATE t SET a = 1;
            UPDATE t SET v=NULL WHERE id=3;
            INSERT INTO t(x) VALUES(1) ON CONFLICT(x) DO UPDATE SET x = NULL;""",
        "view.tsql": "SELECT TOP 2 * FROM [orders] WHERE [id] IS NULL;\nGO\nUPDATE TOP (10) t SET n=0;",
        "setup.sqlite.sql": "CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT);",
        "example.ddl": "CREATE TABLE items (id INT NOT NULL);",
        "app.js": """// [10,2].sort();
            var x = "items.map(parseInt)";
            if (typeof y === "boolean") {} if(x == []){} if (typeof x === "bigint") {}
            if (foo === config.NaN) {} new Promise((resolve) => resolve(1));""",
        "App.java": 'class App { String a="x==null"; boolean valid(String x){return x!=null && "ok".equals(x);} }',
    }.items():
        assert checked(path, src, {}) == ([], True), path
    items = analyze(
        "script.tsql", "SELECT 'GO';\nGO\nDELETE FROM t;\nGO\nUPDATE t SET x=NULL;"
    )
    assert [(i["line"], i["title"]) for i in items] == [
        (3, rules.DELETE.title),
        (5, rules.UPDATE.title),
    ]


def test_sql_join_conditions():
    (item,) = analyze(
        "job.sql",
        "UPDATE c SET touched = CURRENT_TIMESTAMP FROM a JOIN b ON a.id=b.id;",
    )
    assert item["title"] == rules.UPDATE.title
    assert not analyze(
        "job.tsql", "UPDATE c SET x=1 FROM customers c JOIN a ON a.id=c.id;"
    )
    assert not analyze("job.mysql", "UPDATE customers c JOIN a ON a.id=c.id SET c.x=1;")


def test_proposals_cannot_suppress_or_break_checks():
    from cybershell.fixes import candidate

    source = "const ok = x === [];"
    finding = dict(analyze("demo.ts", source)[0], id="demo")
    change = dict(
        id="demo",
        original=source,
        replacement="// @ts-ignore\nconst ok = false;",
        rationale="Disable diagnostic",
    )
    assert not candidate(source, finding, [change])
    files = {"demo.ts": source}
    assert not engine.patches([finding], [change], files)
    assert not engine.patches(
        [finding], [dict(change, replacement="const ok = ;")], files
    )
    assert engine.patches(
        [finding], [dict(change, replacement="const ok = x.length === 0;")], files
    )


def test_partial_sql_preserves_prior_findings_and_ci_state():
    bad = "DELETE FROM customers;\nSELECT * FROM;\nSELECT COUNT(NULL) FROM t;"
    docs = compare.quick(source({"a.sql": bad}))
    assert docs["state"] == "Partial"
    assert [i["line"] for i in docs["findings"]] == [1, 2, 3]
    assert "incomplete" in docs["files"][0]["check"]
    before = compare.quick(source({"a.sql": "SELECT 1;"}))
    assert compare.compare(before, docs)["state"] == "Blocked"
    malformed = compare.quick(source({"a.sql": "SELECT * FROM;"}))
    assert compare.compare(before, malformed)["state"] == "Inconclusive"
    assert compare.compare(docs, malformed)["groups"]["unconfirmed"]


@pytest.mark.parametrize(
    "path,old,new",
    [
        ("a.sql", "DELETE FROM\n old_table;", "DELETE FROM\n new_table;"),
        (
            "A.java",
            "class A { int f(){\n return 2/0;\n}}",
            "class A { int g(){\n return 2/0;\n}}",
        ),
        (
            "a.ts",
            "function a(){\n return xs.map(parseInt);\n}",
            "function b(){\n return xs.map(parseInt);\n}",
        ),
    ],
)
def test_review_identity(path, old, new):
    baseline = compare.quick(source({path: old}))
    assert compare.compare(baseline, compare.quick(source({path: "\n" + old})))[
        "groups"
    ]["persistent"]
    diff = compare.compare(baseline, compare.quick(source({path: new})))
    assert diff["groups"]["new"] and not diff["groups"]["persistent"]


def test_no_source_in_evidence_or_parser_logs(caplog):
    files, hashes, summary = source(
        {
            "a.java": 'class A {String password="DO_NOT_RECORD"; boolean f(String key){return key=="OTHER";}}',
            "b.js": 'const apiKey="DO_NOT_RECORD"; for (const s of ss) s.map(parseInt);',
            "a.sql": "UPDATE t SET password='DO_NOT_RECORD';",
            "b.sql": "SET x = 'ORDINARY_SOURCE_VALUE'; SELECT 1 FROM;",
        }
    )
    assert "DO_NOT_RECORD" not in str((files, summary))
    evidence = compare.quick((files, hashes, summary))
    assert "DO_NOT_RECORD" not in json.dumps(evidence) + caplog.text
    assert "ORDINARY_SOURCE_VALUE" not in json.dumps(evidence) + caplog.text
    assert {rules.IDENTITY.title, rules.RADIX.title, rules.UPDATE.title} <= {
        i["rule"] for i in evidence["findings"]
    }
    assert "ruleContext" not in json.dumps(evidence)


@pytest.fixture
def client(tmp_path):
    with TestClient(
        application(tmp_path / "db"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as c:
        yield c


def audit(client, tmp_path, files, **opts):
    root = tmp_path / "demo"
    root.mkdir(exist_ok=True)
    for p, s in files.items():
        (root / p).write_text(s, encoding="utf-8")
    project = client.post(
        "/api/projects", json=dict(path=str(root), authorized=True)
    ).json()["id"]
    key = client.post(
        "/api/audits", json=dict(project=project, mode="Quick", **opts)
    ).json()["id"]
    client.get(f"/api/audits/{key}/events")
    return client.app.state.db.get("run", key)


def test_scope_and_incremental(client, tmp_path):
    files = {
        "a.sql": "DELETE FROM t;",
        "a.java": 'class A { boolean check(String x){if(x=="OK");return true;} }',
        "a.js": "rows.forEach(async row=>save(row));",
    }
    initial = audit(client, tmp_path, files)
    assert len(initial["findings"]) == 4
    menu = client.get("/api/projects/" + initial["project"] + "/scope").json()[
        "ruleMenu"
    ]
    assert (
        menu["SQL"]["paths"] == ["a.sql"]
        and rules.IDENTITY.title in menu["Java"]["rules"]
    )
    assert rules.FOREACH.title in menu["JavaScript"]["rules"]
    files["a.sql"] = "DELETE FROM t WHERE id=3;"
    again = audit(client, tmp_path, files, incremental=True)
    assert again["delta"]["resolved"] == 1 and again["delta"]["carried"] == 3
    files["a.sql"] = "DELETE FROM t;"
    before = audit(client, tmp_path, files)
    assert before["state"] == "Completed"
    files["a.sql"] = "SELECT * FROM;"
    after = audit(client, tmp_path, files)
    assert after["state"] == "Partial" and after["delta"]["unconfirmed"] == 1


def test_fix_after_sql_reviews_the_changed_copy(client, tmp_path, monkeypatch):
    run = audit(client, tmp_path, {"a.sql": "DELETE FROM orders;"})
    (issue,) = run["findings"]
    assert size(issue)[0] == "Large"
    calls = []

    def invoke(self, role, ctx, settings, stop):
        calls.append(ctx)
        if ctx["phase"] == "repair":
            return dict(
                changes=[
                    dict(
                        id=issue["id"],
                        original="DELETE FROM orders;",
                        replacement="DELETE FROM orders WHERE id=NULL;",
                        rationale="Limit rows.",
                    )
                ]
            ), {}
        return dict(resolved=True, summary="Reviewed", findings=[]), {}

    monkeypatch.setattr(Codex, "invoke", invoke)
    url = f"/api/audits/{run['id']}/fix/{issue['id']}"
    args = dict(
        consent=True, settingsVersion=client.get("/api/state").json()["settingsVersion"]
    )
    assert client.post(url, json=args).status_code == 409 and not calls
    key = client.post(url, json=dict(**args, acknowledged=True)).json()["id"]
    client.get(f"/api/audits/{key}/events")
    fix = client.app.state.db.get("run", key)
    assert calls[0]["finding"]["explanation"] == rules.DELETE.explanation
    assert calls[1]["checksAfter"][0]["title"] == rules.NULL_COMPARISON.title
    assert (
        fix["patches"][0]["state"] == "Rejected"
        and fix["findings"][0]["afterFix"]["issue"] == issue["id"]
    )
    assert (tmp_path / "demo" / "a.sql").read_text() == "DELETE FROM orders;"


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"javac\t21\tpassed\n",
        b"javac\t21\tpassed\ninput\tOther.java\n",
        b"javac\t21\tfailed\ninput\tApp.java\n",
        b"javac\t21\tpassed\ninput\tApp.java\nerror\tApp.java\t1\tcompiler.err.prob.found.req\n",
        b"javac\t21\tfailed\ninput\tApp.java\nerror\tApp.java\t2\tcompiler.err.prob.found.req\n",
    ],
)
def test_invalid_java_evidence(data):
    assert javac.result(data, 0, {"App.java": ""})["state"] == "Inconclusive"


def test_real_java_compiler(tmp_path):
    compiler = shutil.which("javac")
    runtime = shutil.which("java")
    if not runtime or not compiler:
        pytest.skip("Install JDK 21+ for the compiler fixture")
    build = tmp_path / "build"
    build.mkdir()
    try:
        version = subprocess.run(
            [compiler, "-version"], capture_output=True, text=True, timeout=10
        )
    except subprocess.TimeoutExpired:
        pytest.skip(
            "The javac launcher did not respond. Use the JDK bin directory on PATH."
        )
    if version.returncode or not version.stdout.startswith("javac "):
        pytest.skip("Could not determine the javac version.")
    if int(version.stdout.split()[1].split(".")[0]) < 21:
        pytest.skip("This compiler predates Java 21")
    subprocess.run(
        [
            compiler,
            "-proc:none",
            "-d",
            str(build),
            str(ROOT / "runner/java/Check.java"),
        ],
        check=True,
        timeout=25,
    )
    src = tmp_path / "src"
    src.mkdir()
    (src / "AppTest.java").write_text("class AppTest { int x = false; }")

    def check(text, index):
        (src / "App.java").write_text(text)
        output = tmp_path / str(index)
        output.mkdir()
        data = subprocess.check_output(
            [runtime, "-cp", str(build), "Check", str(output)], cwd=src, timeout=25
        )
        assert b"PRIVATE_VALUE" not in data
        return javac.result(data, 0, {"App.java": text})

    failed = check('class App {\nint value="PRIVATE_VALUE"; }', 1)
    assert failed["state"] == "Failed" and failed["diagnostics"] == [
        dict(path="App.java", line=2, code="compiler.err.prob.found.req")
    ]
    assert (
        tools.compare_tests(failed, check("class App {int value=123;}", 2)) == "Passed"
    )
    assert (
        check("import missing.OptionalLibrary; class App {}", 3)["state"]
        == "Inconclusive"
    )


@pytest.mark.skipif(
    not shutil.which("node") or not (ROOT / "web/node_modules/typescript").exists(),
    reason="Install web dependencies first",
)
def test_real_jsdoc_check(tmp_path):
    def run(value, prefix=""):
        src = prefix + "/** @type {number} */\nexport const n = " + value + ";"
        (tmp_path / "total.js").write_text(src)
        output = subprocess.check_output(
            ["node", str(ROOT / "runner/web/check.cjs"), "types"],
            cwd=tmp_path,
            timeout=60,
        )
        return tools.web_result(output, 0, "types", {"total.js": src})

    broken = run("'oops'")
    assert broken["state"] == "Failed" and broken["diagnostics"] == [
        dict(path="total.js", line=2, code=2322)
    ]
    assert tools.compare_tests(broken, run("5")) == "Passed"
    assert run("'oops'", "// @ts-nocheck\n")["state"] == "Inconclusive"
    assert run("'oops'", "// @ts-ignore\n")["state"] == "Inconclusive"


def test_java_and_js_together(client, tmp_path, monkeypatch):
    def runner(files, gen, stop, *, web="off", java=False):
        if java:
            return javac.result(
                b"javac\t21\tfailed\ninput\tA.java\nerror\tA.java\t1\tcompiler.err.prob.found.req\n",
                0,
                files,
            )
        assert web == "types"
        return tools.web_result(
            json.dumps(
                dict(
                    checked=["a.js"],
                    node="24.0.0",
                    typescript="5.9.3",
                    complete=True,
                    cases={"TypeScript compiler": "failed"},
                    diagnostics=[dict(path="a.js", line=1, code=2322)],
                )
            ).encode(),
            0,
            web,
            files,
        )

    monkeypatch.setattr(engine, "run_tests", runner)
    run = audit(
        client,
        tmp_path,
        {"A.java": 'class A{int x="2";}', "a.js": "/** @type {number} */ const x='a';"},
        javaCheck=True,
        webCheck="types",
    )
    assert run["tests"][0]["state"] == "Failed" and len(run["tests"][0]["cases"]) == 2
    assert run["tools"]["javac"] == "21" and run["tools"]["typescript"] == "5.9.3"
    assert (
        "Java compiler" in run["coverage"]["A.java"]
        and "TypeScript compiler" in run["coverage"]["a.js"]
    )
    assert {i["origin"] for i in run["findings"]} == {
        "Java compiler",
        "TypeScript compiler",
    }


@pytest.mark.skipif(
    os.getenv("CYBERSHELL_TEST_JAVA") != "1", reason="Build cybershell-java:1 first"
)
def test_java_container():
    def run(text):
        return tools.run_tests(
            {"App.java": text, "skip.ts": "invalid", "AppTest.java": "invalid"},
            "",
            lambda: False,
            java=True,
        )

    broken = run("class App {int n = false;}")
    assert broken["state"] == "Failed" and broken["checked"] == ["App.java"]
    assert tools.compare_tests(broken, run("class App {int n = 3;}")) == "Passed"
