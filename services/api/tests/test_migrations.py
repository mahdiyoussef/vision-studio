import os
import sqlite3
import subprocess
import sys

import pytest


def test_alembic_upgrade_head_succeeds_on_fresh_db(tmp_path):
    test_db_path = tmp_path / "test_migration.db"
    db_url = f"sqlite+aiosqlite:///{test_db_path}"

    env = os.environ.copy()
    env["DATABASE_URL"] = db_url

    # Upgrade head
    res_upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/alembic.ini", "upgrade", "head"],
        env=env,
        capture_output=True,
        text=True
    )
    assert res_upgrade.returncode == 0, f"Alembic upgrade failed: {res_upgrade.stderr}"
    with sqlite3.connect(test_db_path) as connection:
        project_columns = {row[1] for row in connection.execute("PRAGMA table_info(projects)")}
        assert "release_policy" in project_columns

    # Downgrade base
    res_downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/alembic.ini", "downgrade", "base"],
        env=env,
        capture_output=True,
        text=True
    )
    assert res_downgrade.returncode == 0, f"Alembic downgrade failed: {res_downgrade.stderr}"

    # Upgrade head again
    res_reupgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/alembic.ini", "upgrade", "head"],
        env=env,
        capture_output=True,
        text=True
    )
    assert res_reupgrade.returncode == 0, f"Alembic re-upgrade failed: {res_reupgrade.stderr}"


def test_holdout_migration_adds_column_to_existing_dataset_versions(tmp_path):
    test_db_path = tmp_path / "existing_dataset_versions.db"
    with sqlite3.connect(test_db_path) as connection:
        connection.execute("CREATE TABLE dataset_versions (id TEXT PRIMARY KEY)")
        connection.execute("INSERT INTO dataset_versions (id) VALUES ('legacy')")

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{test_db_path}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/alembic.ini", "upgrade", "head"],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Alembic upgrade failed: {result.stderr}"
    with sqlite3.connect(test_db_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(dataset_versions)")}
        assert "holdout_ratio" in columns
        assert connection.execute("SELECT holdout_ratio FROM dataset_versions WHERE id = 'legacy'").fetchone()[0] == 0


def test_release_policy_migration_updates_existing_stage_history(tmp_path):
    test_db_path = tmp_path / "existing_registry.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{test_db_path}"
    before_release = subprocess.run(
        [
            sys.executable, "-m", "alembic", "-c", "infra/alembic.ini",
            "upgrade", "017_dataset_holdout_ratio",
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    assert before_release.returncode == 0, (
        f"Alembic upgrade failed: {before_release.stderr}"
    )
    with sqlite3.connect(test_db_path) as connection:
        connection.execute("CREATE TABLE model_stage_changes (id INTEGER PRIMARY KEY, model_id TEXT)")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "infra/alembic.ini", "upgrade", "head"],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, f"Alembic upgrade failed: {result.stderr}"
    with sqlite3.connect(test_db_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(model_stage_changes)")}
        assert "release_evidence" in columns


@pytest.mark.asyncio
async def test_seed_script_creates_demo_project(db_engine, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker
    import infra.seed as seed

    session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    monkeypatch.setattr(seed, "engine", db_engine)
    monkeypatch.setattr(seed, "async_session_maker", session_factory)
    await seed.seed_data()

