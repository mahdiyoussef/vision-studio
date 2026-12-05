import sqlite3
from contextlib import closing

import pytest
from httpx import ASGITransport, AsyncClient
from services.api.desktop_catalog import SCHEMA_VERSION, prepare_catalog
from services.api.desktop_entry import DesktopAccess
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route


def test_fresh_catalog_has_a_version_and_no_unneeded_backup(tmp_path):
    path = tmp_path / "workspace" / "vision_studio.db"
    prepare_catalog(path)
    prepare_catalog(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert not (path.parent / "catalog-backups").exists()


def test_upgrades_legacy_catalog_once_and_preserves_the_pre_upgrade_rows(tmp_path):
    path = tmp_path / "vision_studio.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE users(id TEXT PRIMARY KEY);
            CREATE TABLE projects(id TEXT PRIMARY KEY);
            CREATE TABLE project_classes(id TEXT PRIMARY KEY);
            CREATE TABLE media_assets(id TEXT PRIMARY KEY);
            CREATE TABLE media_import_sessions(id TEXT PRIMARY KEY);
            CREATE TABLE training_runs(id TEXT PRIMARY KEY);
            INSERT INTO training_runs VALUES ('legacy run');
        """)
    prepare_catalog(path)
    prepare_catalog(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT id, execution_mode FROM training_runs").fetchall() == [
            ("legacy run", "unknown")
        ]
        assert "recipe_id" in {col[1] for col in db.execute("PRAGMA table_info(projects)")}
        assert "receipt" in {col[1] for col in db.execute("PRAGMA table_info(media_import_sessions)")}
        assert {col[1] for col in db.execute("PRAGMA table_info(training_runs)")} == {
            "id",
            "execution_mode",
            "device",
            "best_metric",
            "dataset_version_id",
            "attempt",
            "worker_token",
            "lease_expires_at",
        }
    (backup,) = (path.parent / "catalog-backups").glob("*.sqlite")
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("SELECT * FROM training_runs").fetchall() == [("legacy run",)]
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert {col[1] for col in db.execute("PRAGMA table_info(projects)")} == {"id"}


@pytest.mark.parametrize("pragma", ["application_id=1", f"user_version={SCHEMA_VERSION + 1}"])
def test_refuses_foreign_or_future_catalog_without_modifying_it(tmp_path, pragma):
    path = tmp_path / "vision_studio.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA {pragma}")
        db.commit()
    original = path.read_bytes()
    with pytest.raises(RuntimeError, match="different application or a newer version"):
        prepare_catalog(path)
    assert path.read_bytes() == original


def test_backup_failure_leaves_catalog_unchanged(tmp_path):
    path = tmp_path / "vision_studio.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE users(id TEXT);
            CREATE TABLE projects(id TEXT);
            CREATE TABLE project_classes(id TEXT);
            CREATE TABLE media_assets(id TEXT);
        """)
    (path.parent / "catalog-backups").write_text("path occupied")
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        prepare_catalog(path)
    assert path.read_bytes() == original


@pytest.mark.asyncio
async def test_sidecar_requires_launcher_session_header():
    async def health(_):
        return PlainTextResponse("healthy")

    app = DesktopAccess(Starlette(routes=[Route("/health", health)]), "session-token")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        rejected = await client.get("/health")
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "access_denied"
        assert rejected.json()["error"]["request_id"] == rejected.headers["X-Request-ID"]
        assert (
            await client.get("/health", headers={"x-visionstudio-session": "wrong"})
        ).status_code == 403
        assert (
            await client.get("/health", headers={"x-visionstudio-session": "session-token"})
        ).text == "healthy"


@pytest.mark.asyncio
async def test_sidecar_rejects_unauthorized_websocket_before_dispatch():
    async def unexpected_dispatch(*_):
        pytest.fail("Unauthorized requests must be rejected before route dispatch.")

    events = []

    async def send(event):
        events.append(event)

    gateway = DesktopAccess(unexpected_dispatch, "session-token")
    await gateway({"type": "websocket", "headers": []}, unexpected_dispatch, send)
    assert events == [{"type": "websocket.close", "code": 1008}]


def test_pre_upgrade_backup_includes_committed_wal_content(tmp_path):
    path = tmp_path / "vision_studio.db"
    # Keep an open connection so the original main database does not absorb the WAL.
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.executescript("""
            CREATE TABLE users(id TEXT);
            CREATE TABLE projects(id TEXT);
            CREATE TABLE project_classes(id TEXT);
            CREATE TABLE media_assets(id TEXT);
            INSERT INTO projects VALUES ('committed-in-wal');
        """)
        assert (tmp_path / "vision_studio.db-wal").exists()
        prepare_catalog(path)
    (backup,) = (tmp_path / "catalog-backups").glob("*.sqlite")
    with closing(sqlite3.connect(backup)) as restored:
        assert restored.execute("SELECT id FROM projects").fetchall() == [("committed-in-wal",)]
