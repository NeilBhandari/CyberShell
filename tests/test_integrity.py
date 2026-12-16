"""Regressions for the Phase 7 file handoff audit. Only temporary files are edited."""

import io
import os
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cybershell import delivery
from cybershell import local_changes as local
from cybershell.api import application
from cybershell.engine import Engine, create, unified
from cybershell.models import Audit
from cybershell.snapshot import snapshot
from cybershell.store import Store

OLD = "value = 1\n"
NEW = "value = 2\n"
EDITOR = "value = 3\n"


@pytest.fixture
def store(tmp_path):
    db = Store(tmp_path / "state.sqlite")
    try:
        yield db
    finally:
        db.db.close()


def approved(store, root, names=("cart.py",)):
    root.mkdir()
    for name in names:
        (root / name).write_bytes(OLD.encode())
    disk = {}
    _, hashes, _ = snapshot(root, disk_hashes=disk)
    project = dict(id="demo", name="src", path=str(root), head="edit")
    store.put("project", "demo", project)
    store.put(
        "run",
        "audit",
        dict(
            id="audit", project="demo", state="Completed", diskHashes=disk, findings=[]
        ),
    )
    store.put(
        "run",
        "edit",
        dict(
            id="edit",
            project="demo",
            state="Completed",
            fix=dict(audit="audit"),
            hashes=hashes,
            patches=[
                dict(
                    id="one",
                    state="Approved",
                    path=names[0],
                    diff=unified(names[0], OLD, NEW),
                )
            ],
            events=[],
        ),
    )
    store.put("copy", "edit", {name: dict(base=OLD, text=NEW) for name in names})
    return project


@pytest.mark.parametrize("undo", [False, True])
def test_save_after_last_read_is_preserved(tmp_path, store, monkeypatch, undo):
    root = tmp_path / "src"
    project = approved(store, root)
    preview, _ = local.preflight(store, project)
    if undo:
        local.apply(store, project, "edit", preview["review"])
        project = store.get("project", "demo")
    install = local.install

    def race(temp, path):
        path.write_bytes(EDITOR.encode())
        install(temp, path)

    monkeypatch.setattr(local, "install", race)
    with pytest.raises(local.WriteConflict, match="restored"):
        if undo:
            local.rollback(store, project, "edit")
        else:
            local.apply(store, project, "edit", preview["review"])
    assert (root / "cart.py").read_bytes() == EDITOR.encode()
    assert store.get("project", "demo") == project
    assert not list(root.glob(".cybershell-*"))


@pytest.mark.parametrize("interrupted", [False, True])
def test_only_recover_attempted_files(tmp_path, store, monkeypatch, interrupted):
    root = tmp_path / "src"
    project = approved(store, root, ("a.py", "b.py"))
    preview, _ = local.preflight(store, project)
    install = local.install

    def race(temp, path):
        if interrupted and temp.read_text() == OLD:
            raise OSError("busy")
        install(temp, path)
        if path.name == "a.py" and path.read_text() == NEW:
            (root / "b.py").write_bytes(EDITOR.encode())

    monkeypatch.setattr(local, "install", race)
    with pytest.raises(ValueError):
        local.apply(store, project, "edit", preview["review"])
    state = store.get("project", "demo")
    if interrupted:
        assert state["pendingPaths"] == ["a.py"]
        monkeypatch.setattr(local, "install", install)
        local.rollback(store, state, "edit")
    assert store.get("project", "demo") == project
    assert (root / "a.py").read_text() == OLD
    assert (root / "b.py").read_text() == EDITOR


def test_renamed_file_was_never_installed(tmp_path, store, monkeypatch):
    root = tmp_path / "src"
    project = approved(store, root, ("a.py", "b.py"))
    preview, _ = local.preflight(store, project)
    install = local.install

    def race(temp, path):
        install(temp, path)
        if path.name == "a.py" and path.read_text() == NEW:
            (root / "b.py").rename(root / "renamed.py")

    monkeypatch.setattr(local, "install", race)
    with pytest.raises(FileNotFoundError):
        local.apply(store, project, "edit", preview["review"])
    assert store.get("project", "demo") == project
    assert not store.get("local_backup", "edit")
    assert (root / "a.py").read_text() == (root / "renamed.py").read_text() == OLD


def test_recovery_reports_unknown_displaced_bytes_after_crash(tmp_path, monkeypatch):
    root = tmp_path / "src"
    db = Store(tmp_path / "journal.sqlite")
    project = approved(db, root)
    preview, _ = local.preflight(db, project)
    install = local.install

    def crash(temp, path):
        path.write_bytes(EDITOR.encode())
        install(temp, path)
        raise SystemExit()

    monkeypatch.setattr(local, "install", crash)
    with pytest.raises(SystemExit):
        local.apply(db, project, "edit", preview["review"])
    db.db.close()
    monkeypatch.setattr(local, "install", install)
    db = Store(tmp_path / "journal.sqlite")
    try:
        pending = db.get("project", "demo")
        original = local.displaced(root / pending["pendingFiles"]["cart.py"][0])
        with pytest.raises(ValueError, match="additional save") as error:
            local.rollback(db, pending, "edit")
        assert original.name in str(error.value)
        assert original.read_text() == EDITOR
        assert db.get("project", "demo")["pendingLocal"] == "edit"
        original.rename(tmp_path / "editor.txt")
        local.rollback(db, pending, "edit")
        assert (root / "cart.py").read_text() == OLD
        assert (tmp_path / "editor.txt").read_text() == EDITOR
    finally:
        db.db.close()


def test_export_rejects_case_only_rename(tmp_path, store):
    root = tmp_path / "src"
    project = approved(store, root)
    blob, omitted = delivery.export_zip(store, project)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert omitted == 0 and z.read("cart.py") == NEW.encode()
    (root / "cart.py").rename(root / "rename.py")
    (root / "rename.py").rename(root / "Cart.py")
    with pytest.raises(ValueError, match="case"):
        delivery.export_zip(store, project)


def test_subfolder_both_patch_exports_target_checkout_relative_file(tmp_path):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    root = checkout / "my src (v2)"
    with TestClient(application(tmp_path / "db"), base_url="http://127.0.0.1") as c:
        db = c.app.state.db
        project = approved(db, root)
        (checkout / "cart.py").write_bytes(OLD.encode())
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR")
        }
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

        def git(*args, raw=None):
            return subprocess.run(
                ["git", "-c", "core.autocrlf=false", *args],
                cwd=checkout,
                input=raw,
                capture_output=True,
                env=env,
            )

        git("init", "-q").check_returncode()
        git("add", "cart.py", "my src (v2)/cart.py").check_returncode()
        result = c.get("/api/projects/demo/delivery").json()
        single = c.get("/api/audits/edit/patch/one").json()["diff"]
        assert single == result["patch"] == unified("my src (v2)/cart.py", OLD, NEW)
        git("apply", "--check", "-", raw=single.encode()).check_returncode()
        (root / "cart.py").write_bytes(EDITOR.encode())
        assert git("apply", "--check", "-", raw=single.encode()).returncode != 0
        assert delivery.patch_prefix(dict(project, github=True)) == ""
        with pytest.raises(ValueError, match="Git root changed"):
            delivery.details(db, dict(project, gitPrefix="other/"))


def test_directory_errors_block_incomplete_run_and_export(tmp_path, store, monkeypatch):
    root = tmp_path / "repo"
    (root / "library").mkdir(parents=True)
    (root / "main.py").write_text(OLD)
    (root / "library/cart.py").write_text("def cart(items=[]):\n    return items\n")
    project = dict(id="demo", name="demo", path=str(root))
    store.put("project", "demo", project)

    def audit():
        return Engine(
            store, create(store, Audit(project="demo", mode="Quick"))
        ).execute()

    before = audit()
    assert before["state"] == "Completed" and len(before["findings"]) == 1
    scan = os.scandir

    def denied(path):
        if isinstance(path, (str, Path)) and Path(path) == root / "library":
            raise PermissionError(13, "Access denied", str(path))
        return scan(path)

    monkeypatch.setattr(os, "scandir", denied)
    result = audit()
    assert result["state"] == "Paused" and "library" in result["error"]
    assert store.previous("demo", "")["id"] == before["id"]
    with pytest.raises(ValueError, match="incomplete"):
        delivery.export_zip(store, project)
