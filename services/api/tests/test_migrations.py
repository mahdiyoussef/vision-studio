import os
import sys
import subprocess
import pytest
from infra.seed import seed_data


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


@pytest.mark.asyncio
async def test_seed_script_creates_demo_project(db_engine):
    # Run seed script
    await seed_data()

