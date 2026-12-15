"""Schema compatibility column definitions for SQLite upgrades on startup."""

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
