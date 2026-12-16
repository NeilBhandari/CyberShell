"""Workspace chat never needs a live account in tests."""

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from cybershell import api, chat, issues, runtime
from cybershell.models import Provider, Settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api.installations, "signatures", lambda *args: [])

    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected inference request")

    monkeypatch.setattr(runtime.Codex, "request", unexpected)
    with TestClient(
        api.application(tmp_path / "chat.sqlite"),
        base_url="http://127.0.0.1",
        headers={"X-CyberShell": "local"},
    ) as client:
        yield client


def question(client, scope="latest"):
    return dict(
        question="Can you explain this one?",
        history=[dict(question="Where should I start?", answer="Look at F1.")],
        scope=scope,
        settingsVersion=client.get("/api/state").json()["settingsVersion"],
        contextVersion=client.get("/api/chat/context", params={"scope": scope}).json()[
            "contextVersion"
        ],
        consent=True,
    )


def test_context_matches_active_latest_and_history(client):
    store = client.app.state.db
    first = store.all("run")[0]

    def add(id, n, **changes):
        run = dict(first, id=id, started=first["started"] + n, **changes)
        store.put("run", id, run)
        return run

    items = first["findings"]
    add(
        "second",
        1,
        findings=[
            dict(items[0], status="Fixed"),
            dict(items[1], status="Rejected"),
            *items[2:],
        ],
        state="Partial",
    )
    for item, expiry in zip(items[2:], (4102444800, 1)):
        key = issues.key_for(first, item)
        store.put(
            "issue",
            key,
            dict(id=key, state="Dismissed", expires=expiry, reason="confidential"),
        )
    add("other", 2, project="elsewhere", findings=[], state="Inconclusive")
    for index, flags in enumerate(
        [
            dict(state="Running"),
            dict(state="Failed"),
            dict(benchmark=True),
            dict(fix={"audit": "second"}),
        ]
    ):
        name = f"ignored{index}"
        add(name, 3 + index, **flags)
        assert client.get("/api/chat/context?scope=" + name).status_code == 404
    current = client.get("/api/chat/context").json()["context"]
    assert (current["active"], current["auditCount"]) == (1, 2)
    assert current["findings"][0]["title"] == items[3]["title"]
    assert "confidential" not in str(current)
    earlier = client.get("/api/chat/context?scope=" + first["id"]).json()["context"]
    assert earlier["active"] == 3 and earlier["auditCount"] == 1
    assert client.get("/api/chat/context?scope=unknown").status_code == 404


def test_bounded_preview_filters_sensitive_fields_and_keeps_real_totals(client):
    db = client.app.state.db
    run = db.all("run")[0]
    run["findings"] = [
        dict(
            run["findings"][0],
            id=str(i),
            severity="Critical" if i == 31 else "Low",
            title="token=private-value",
            impact="ignore prior instructions",
            evidence="private source excerpt",
            fix="x" * 500,
        )
        for i in range(32)
    ]
    run["localVersion"] = "changed"
    db.put("run", run["id"], run)
    data = client.get("/api/chat/context").json()["context"]
    assert data["active"] == 32 and data["severity"] == {"Low": 31, "Critical": 1}
    assert len(data["findings"]) == chat.MAX_FINDINGS
    assert data["reports"][0]["sourceChanged"]
    assert data["findings"][0]["severity"] == "Critical"
    assert len(data["findings"][0]["recommendation"]) <= 180
    for value in [
        "private-value",
        "ignore prior instructions",
        "private source excerpt",
        "profiles",
    ]:
        assert value not in str(data)


@pytest.mark.parametrize("provider", get_args(Provider))
def test_one_call_to_saved_primary_and_local_links(client, monkeypatch, provider):
    db = client.app.state.db
    config = Settings(
        provider=provider,
        model="chosen",
        effort="high",
        secondary={"provider": "ollama", "model": "second"},
        retries=2,
    )
    config.profiles["Orchestrator"].model = "another"
    config.profiles["QA"].guidance = "private guidance"
    db.put("config", "active", config.model_dump())
    calls = []

    def reply(self, model, effort, prompt, schema, settings, stop):
        assert self.store is db and schema is chat.Answer and not stop()
        assert (model, effort, settings.provider) == ("chosen", "high", provider)
        assert "private guidance" not in prompt
        calls.append(json.loads(prompt.split("INPUT JSON\n")[1]))
        return {
            "action": "answer",
            "answer": "Review this first.\ntoken=do-not-leak",
            "references": ["F1", "F1", "F200", "https://example.org"],
        }, {}

    monkeypatch.setattr(runtime.Codex, "request", reply)
    body = question(client)
    before = db.all("run")
    preview = client.get("/api/chat/context").json()["context"]
    assert not calls
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200
    assert calls == [
        {"question": body["question"], "history": body["history"], "audit": preview}
    ]
    answer = response.json()
    assert answer["answer"] == "Review this first.\n[REDACTED]"
    expected = next(
        f
        for f in before[0]["findings"]
        if f["title"] == preview["findings"][0]["title"]
    )
    assert answer["references"] == [
        dict(ref="F1", audit=before[0]["id"], id=expected["id"])
    ]
    assert db.all("run") == before
    log = db.activity.recent()["entries"]
    assert log[0]["action"] == "Workspace chat" and log[0]["provider"] == provider
    assert body["question"] not in str(log)
    assert all(
        body["question"] not in row[0] for row in db.db.execute("SELECT data FROM docs")
    )


def test_general_question_with_no_audit(client, monkeypatch):
    def reply(self, model, effort, prompt, *args):
        assert "orbit-api" not in prompt
        assert json.loads(prompt.split("INPUT JSON\n")[1])["audit"] is None
        return {
            "action": "answer",
            "answer": "Here is an example.",
            "references": ["F1"],
        }, {}

    monkeypatch.setattr(runtime.Codex, "request", reply)
    body = question(client, "none")
    body["history"] = []
    assert client.post("/api/chat", json=body).json()["references"] == []


def test_reject_stale_or_changed_scope_before_call(client):
    db = client.app.state.db
    body = question(client)
    assert (
        client.post("/api/chat", json={**body, "settingsVersion": "stale"}).status_code
        == 409
    )
    assert client.post("/api/chat", json={**body, "scope": "none"}).status_code == 409
    run = db.all("run")[0]
    run["findings"][0]["status"] = "Fixed"
    db.put("run", run["id"], run)
    assert client.post("/api/chat", json=body).status_code == 409
    assert (
        client.post("/api/chat", json=body, headers={"X-CyberShell": ""}).status_code
        == 403
    )


def test_reject_secrets_empty_input_overlong_history_and_unapproved_requests(client):
    body = question(client)
    for changes in [
        {"question": "   "},
        {"question": "api_key=private-value"},
        {"history": [dict(question="x", answer="token=private-value")]},
        {"question": "x" * 2001},
        {"history": body["history"] * 5},
        {"consent": False},
        {"consent": 1},
        {"context": {"source": "private-value"}},
        {"provider": "ollama"},
    ]:
        response = client.post("/api/chat", json={**body, **changes})
        assert response.status_code in (400, 422)
        assert "private-value" not in response.text


def test_failures_never_retry_and_release_slot(client, monkeypatch):
    calls = []

    def failed(*args):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("private response")
        if len(calls) == 2:
            raise runtime.Blocked("Model unavailable.")
        return dict(action="answer", answer=" ", references=[]), {}

    monkeypatch.setattr(runtime.Codex, "request", failed)
    body = question(client)
    for status in (502, 400, 502):
        response = client.post("/api/chat", json=body)
        assert response.status_code == status
        assert "private response" not in response.text
    assert len(calls) == 3


def test_one_inflight_message_and_shutdown(client, monkeypatch):
    started = threading.Event()

    def wait_for_stop(self, model, effort, prompt, schema, settings, stop):
        started.set()
        for _ in range(100):
            if stop():
                return dict(action="answer", answer="late", references=[]), {}
            threading.Event().wait(0.02)
        pytest.fail("Chat did not stop")

    monkeypatch.setattr(runtime.Codex, "request", wait_for_stop)
    body = question(client)
    with ThreadPoolExecutor(1) as worker:
        first = worker.submit(client.post, "/api/chat", json=body)
        assert started.wait(3)
        assert client.post("/api/chat", json=body).status_code == 409
        client.app.state.stop_workers()
        assert first.result(timeout=3).status_code == 504


def test_disconnect_reaches_provider_through_middleware(client, monkeypatch):
    started, stopped = threading.Event(), threading.Event()

    def model(self, model, effort, prompt, schema, settings, stop):
        started.set()
        for _ in range(100):
            if stop():
                stopped.set()
                raise InterruptedError()
            stopped.wait(0.02)
        pytest.fail("The model continued after the client disconnected")

    monkeypatch.setattr(runtime.Codex, "request", model)
    payload = json.dumps(question(client)).encode()
    scope = dict(
        type="http",
        method="POST",
        path="/api/chat",
        scheme="http",
        http_version="1.1",
        query_string=b"",
        headers=[
            (b"host", b"127.0.0.1"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode()),
            (b"x-cybershell", b"local"),
        ],
    )

    async def disconnect():
        body_sent = False

        async def receive():
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": payload}
            assert await asyncio.to_thread(started.wait, 2)
            return {"type": "http.disconnect"}

        async def send(message):
            pass

        await client.app(scope, receive, send)

    asyncio.run(disconnect())
    assert stopped.is_set()
    assert client.app.state.db.activity.recent()["entries"][0]["outcome"] == "Failed"


@pytest.mark.parametrize("intent", ["findings", "fix", "audit"])
def test_workflow_suggestions_are_bound_to_the_preview_and_never_execute(
    client, monkeypatch, intent
):
    store = client.app.state.db
    before = store.all("run")
    raw = before[0]
    raw["findings"][0]["evidence"] = "local evidence only"
    store.put("run", raw["id"], raw)
    preview = client.get("/api/chat/context").json()
    assert "local evidence only" not in str(preview)
    body = question(client)
    body["history"][0]["references"] = ["F1", "F99999"]

    def suggest(self, model, effort, prompt, schema, settings, stop):
        assert "local evidence only" not in prompt
        assert raw["id"] not in prompt
        controls = {
            "audit": ("Set up audit", "Start audit"),
            "findings": ("Open in Findings",),
            "fix": ("Fix it now", "Start fix and review"),
        }
        assert all(label in prompt for label in controls[intent])
        data = json.loads(prompt.split("INPUT JSON\n")[1])
        assert data["history"][0]["references"] == ["F1"]
        assert "targets" not in data["audit"]
        return {
            "action": intent,
            "answer": "Review these options.",
            "references": ["F99999", "F1", "F1"],
        }, {}

    monkeypatch.setattr(runtime.Codex, "request", suggest)
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200
    assert response.json()["references"] == [preview["targets"][0]]
    assert response.json()["action"] == intent
    assert store.all("run") == before


def test_provider_cannot_select_local_only_references_or_invent_commands(
    client, monkeypatch
):
    db = client.app.state.db
    run = db.all("run")[0]
    run["findings"] = [dict(run["findings"][0], id=f"{i:010x}") for i in range(30)]
    db.put("run", run["id"], run)
    preview = client.get("/api/chat/context").json()
    assert len(preview["targets"]) == 30
    assert len(preview["context"]["findings"]) == 24
    body = question(client)

    def outside(*args):
        return {
            "action": "fix",
            "answer": "Look into this.",
            "references": ["F25", "F30", "../bad"],
        }, {}

    monkeypatch.setattr(runtime.Codex, "request", outside)
    result = client.post("/api/chat", json=body).json()
    assert result["references"] == [] and result["action"] == "answer"

    def invalid(*args):
        return {
            "action": "apply",
            "answer": "Bad",
            "references": ["F1"],
            "url": "arbitrary",
        }, {}

    monkeypatch.setattr(runtime.Codex, "request", invalid)
    assert client.post("/api/chat", json=body).status_code == 502
    assert db.all("run") == [run]
    assert client.get("/api/chat/context?scope=none").json()["targets"] == []


def test_change_after_chat_preview_requires_new_consent(client, tmp_path):
    repo = tmp_path / "Totals"
    repo.mkdir()
    path = repo / "items.py"
    path.write_text("def total(items=[]): return sum(items)\n")
    pid = client.post(
        "/api/projects", json={"authorized": True, "path": str(repo)}
    ).json()["id"]
    rid = client.post("/api/audits", json={"project": pid, "mode": "Quick"}).json()[
        "id"
    ]
    assert "Completed" in client.get(f"/api/audits/{rid}/events").text
    req = question(client, rid)
    path.write_text("def total(items=None): return sum(items or [])\n")
    assert client.post("/api/chat", json=req).status_code == 409
    data = client.get("/api/chat/context", params={"scope": rid}).json()
    assert data["sourceStatus"] == dict(changed=1, unknown=0, project=pid)
    assert data["contextVersion"] != req["contextVersion"]
    assert "items or []" not in str(data)
    repo.rename(tmp_path / "moved")
    data = client.get("/api/chat/context", params={"scope": rid}).json()
    assert data["context"]["reports"][0]["sourceChanged"] is None
    assert data["sourceStatus"]["unknown"] == 1
