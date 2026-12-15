import json
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient

from cybershell import cloud
from cybershell.api import application
from cybershell.engine import Engine, create
from cybershell.models import Audit, Settings
from cybershell.runtime import Blocked, Codex


@pytest.mark.parametrize("provider", ["anthropic", "xai", "openrouter"])
def test_session_and_routing(tmp_path, monkeypatch, provider):
    token = "test-value-12345"
    monkeypatch.setattr(cloud, "_session", {})
    monkeypatch.setenv(cloud.SERVICES[provider][1], "other-value")
    calls = []

    @contextmanager
    def stream(method, url, **kwargs):
        calls.append((method, url))
        assert url.startswith(cloud.SERVICES[provider][0] + "/")
        assert token in str(kwargs["headers"])
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        if method == "GET":
            data = {"data": [{"id": "model", "canonical_slug": "explicit-catalog-id"}]}
        else:
            msg = json.dumps({"strategy": "Ready", "agents": []})
            if provider == "anthropic":
                assert url.endswith("/messages")
                data = dict(content=[dict(type="text", text=msg)])
            else:
                assert url.endswith("/chat/completions")
                data = dict(choices=[dict(message=dict(content=msg))])
                if provider == "openrouter":
                    data["model"] = "explicit-catalog-id"
        yield httpx.Response(200, json=data)

    monkeypatch.setattr(cloud.httpx, "stream", stream)
    with TestClient(
        application(tmp_path / "db"),
        base_url="http://127.0.0.1:8717",
        headers={"x-cybershell": "local"},
    ) as c:
        url = "/api/keys/" + provider
        result = c.post(url, json={"key": token})
        assert result.is_success and token not in result.text
        assert token not in c.get("/api/state").text
        assert token not in str(list(c.app.state.db.db.iterdump()))
        test = c.post("/api/runtime/test", json=dict(provider=provider, model="model"))
        assert test.is_success and [m for m, _ in calls] == ["GET", "POST"]
        if provider == "openrouter":
            assert test.json()["usage"] == dict(
                reportedModel="explicit-catalog-id", identity="catalog alias"
            )
        with pytest.raises(Blocked):
            Codex().invoke(
                "Orchestrator",
                {},
                Settings(provider=provider, model="model"),
                lambda: True,
            )
        assert sum(m == "POST" for m, _ in calls) == 1
        assert c.post(url, json={"key": None}).json() == {"configured": False}


def test_independent_second_review(tmp_path):
    class Runtime:
        def invoke(self, role, context, settings, stop):
            if role == "Orchestrator":
                return {"strategy": "check", "agents": []}, {}
            assert role == "Verification" and "review" not in context["findings"][0]
            vote = "reject" if settings.provider == "anthropic" else "supported"
            return {
                "decisions": [
                    dict(id=context["findings"][0]["id"], decision=vote, reason="Test")
                ]
            }, {}

    with TestClient(
        application(tmp_path / "db"), base_url="http://127.0.0.1:8717"
    ) as c:
        db = c.app.state.db
        db.put(
            "config",
            "active",
            dict(secondary=dict(provider="anthropic", model="other")),
        )
        r = Engine(
            db,
            create(db, Audit(project="sample", consent=True, calls=3)),
            runtime=Runtime(),
        ).execute()
        assert r["state"] == "Partial" and r["findings"][-1]["unreviewed"]
        assert r["usage"][-1]["provider"] == "anthropic"
        assert r["findings"][0]["secondReview"].startswith("reject")
        assert all(f["status"] == "Needs review" for f in r["findings"])
