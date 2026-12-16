from fastapi.testclient import TestClient

from cybershell.api import application


def test_lifecycle(tmp_path):
    headers = {"x-cybershell": "local"}
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "cart.py").write_text("def shared(x=[]): return x")
    with TestClient(
        application(tmp_path / "test.db"), base_url="http://127.0.0.1:8717"
    ) as client:
        assert (
            client.get("/api/state", headers={"host": "example.org"}).status_code == 403
        )
        assert client.post("/api/projects", json={}).status_code == 403
        assert (
            client.get(
                "/api/state", headers={"origin": "https://example.org"}
            ).status_code
            == 403
        )
        client.headers.update(headers)
        assert (
            client.post(
                "/api/projects", json={"path": str(folder), "authorized": False}
            ).status_code
            == 422
        )
        project = client.post(
            "/api/projects", json={"path": str(folder), "authorized": True}
        ).json()["id"]
        assert client.post("/api/audits", json={"project": project}).status_code == 400
        key = client.post(
            "/api/audits", json={"project": project, "mode": "Quick"}
        ).json()["id"]
        events = client.get(f"/api/audits/{key}/events").text
        assert "Completed" in events
        exported = client.get(f"/api/audits/{key}/report").text
        assert "Mutable default" in exported
        assert (
            "Python creates the default once" in events
            and "Python creates the default once" in exported
        )
        labels = ["Evidence —", "Impact —", "Recommendation —", "Explanation —"]
        assert [exported.index(label) for label in labels] == sorted(
            exported.index(label) for label in labels
        )
        settings = client.get("/api/state").json()["settings"]
        settings["profiles"]["QA"]["guidance"] = "Check rounding."
        assert (
            client.post(
                "/api/settings",
                json=dict(
                    settings,
                    configVersion=client.get("/api/state?compact=true").json()[
                        "configVersion"
                    ],
                ),
            ).status_code
            == 200
        )
        settings["parallel"] = 99
        assert (
            client.post(
                "/api/settings",
                json=dict(
                    settings,
                    configVersion=client.get("/api/state?compact=true").json()[
                        "configVersion"
                    ],
                ),
            ).status_code
            == 422
        )
        assert (
            client.get("/api/state").json()["settings"]["profiles"]["QA"]["guidance"]
            == "Check rounding."
        )
