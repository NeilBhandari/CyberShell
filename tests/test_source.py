from fastapi.testclient import TestClient

from cybershell.api import application


def test_project_source_is_scoped_redacted_and_current(tmp_path):
    root = tmp_path / "Order service"
    nested = root / "lib"
    nested.mkdir(parents=True)
    (root / ".env").write_text("ignored")
    (root / "credentials.json").write_text('{"name":"private"}')
    (tmp_path / "outside.py").write_text("never read")
    app = nested / "cart.py"
    app.write_text('API_KEY = "dummy-hidden-value"\nprint("new")')
    db = tmp_path / "state.sqlite"
    with TestClient(
        application(db),
        base_url="http://127.0.0.1:8717",
        headers={"X-CyberShell": "local"},
    ) as client:
        key = client.post(
            "/api/projects", json={"path": f'"{root}"', "authorized": True}
        ).json()["id"]
        assert (
            key
            == client.post(
                "/api/projects", json={"path": str(root), "authorized": True}
            ).json()["id"]
        )
        url = f"/api/projects/{key}/source"
        res = client.get(url)
        assert res.headers["cache-control"] == "no-store"
        assert res.json()["paths"] == ["lib/cart.py"]
        assert res.json()["text"] == '[REDACTED]\nprint("new")'
        for name in [
            ".env",
            "credentials.json",
            "../outside.py",
            str(app),
            "lib/../lib/cart.py",
        ]:
            assert client.get(url, params={"file": name}).status_code == 404
        sample = client.get("/api/state").json()["runs"][0]["id"]
        assert client.get(url, params={"audit": sample}).status_code == 404
        audit = client.post(
            "/api/audits", json={"project": key, "mode": "Quick"}
        ).json()["id"]
        assert "Completed" in client.get(f"/api/audits/{audit}/events").text
        assert not client.get(url, params={"audit": audit}).json()["changed"]
    app.write_text("print('edited')")
    with TestClient(application(db), base_url="http://127.0.0.1:8717") as client:
        result = client.get(url, params={"audit": audit}).json()
        assert result["changed"] and "edited" in result["text"]
        assert client.get("/api/projects/invalid/source").status_code == 404
