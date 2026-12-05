"""Upgrade the installed SQLite catalog after publishing a consistent backup."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

SCHEMA_VERSION = 5
WORKFLOW_COLUMNS = {
    "projects": ("recipe_id", "VARCHAR(32)"),
    "media_import_sessions": ("receipt", "JSON"),
    "media_geo_references": ("source_metadata", "JSON"),
}
LINT_COLUMNS = {
    "rule_version": "INTEGER NOT NULL DEFAULT 1",
    "issue_signature": "VARCHAR(64)",
    "dismissal_reason": "TEXT",
}
TRAINING_JOB_COLUMNS = {
    "attempt": "INTEGER NOT NULL DEFAULT 0",
    "worker_token": "VARCHAR(36)",
    "lease_expires_at": "INTEGER",
}
TRAINING_COLUMNS = {
    "dataset_version_id": "VARCHAR(36) REFERENCES dataset_versions(id) ON DELETE SET NULL",
    "device": "VARCHAR(50)",
    "best_metric": "JSON",
    "execution_mode": "VARCHAR(10) NOT NULL DEFAULT 'unknown'",
    **TRAINING_JOB_COLUMNS,
}


def prepare_catalog(path: Path) -> None:
    if path.is_symlink():
        raise RuntimeError(
            "The desktop catalog must be a regular file in the application data directory."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if db.execute("PRAGMA application_id").fetchone()[0] or version > SCHEMA_VERSION:
            raise RuntimeError(
                "This catalog belongs to a different application or a newer version of Vision Studio."
            )
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("The desktop catalog did not pass the SQLite integrity check.")
        if version == SCHEMA_VERSION:
            db.commit()
            return

        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if tables:
            if not {"users", "projects", "project_classes", "media_assets"} <= tables:
                raise RuntimeError("The existing file is not a recognized Vision Studio catalog.")
            _backup_catalog(path)

        if "training_runs" in tables:
            columns = {row[1] for row in db.execute("PRAGMA table_info(training_runs)")}
            for name, definition in TRAINING_COLUMNS.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE training_runs ADD COLUMN {name} {definition}")
        if "media_assets" in tables:
            media_columns = {row[1] for row in db.execute("PRAGMA table_info(media_assets)")}
            if "capture_group" not in media_columns:
                db.execute("ALTER TABLE media_assets ADD COLUMN capture_group VARCHAR(100)")
        if "lint_flags" in tables:
            lint_columns = {row[1] for row in db.execute("PRAGMA table_info(lint_flags)")}
            for name, definition in LINT_COLUMNS.items():
                if name not in lint_columns:
                    db.execute(f"ALTER TABLE lint_flags ADD COLUMN {name} {definition}")
        for table, (column, definition) in WORKFLOW_COLUMNS.items():
            if table in tables and column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        db.commit()


def _backup_catalog(path: Path) -> None:
    directory = path.parent / "catalog-backups"
    directory.mkdir(exist_ok=True)
    with NamedTemporaryFile(
        prefix=".pre-upgrade-", suffix=".sqlite", dir=directory, delete=False
    ) as temp:
        staging = Path(temp.name)
    try:
        # Use a separate read connection while the migration connection holds the writer lock.
        with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(staging)) as target:
            source.backup(target)
        os.replace(staging, staging.with_name(staging.name.removeprefix(".")))
    finally:
        staging.unlink(missing_ok=True)
