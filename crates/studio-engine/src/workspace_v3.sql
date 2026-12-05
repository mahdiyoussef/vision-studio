CREATE TABLE cvat_sync_bindings (
    id TEXT PRIMARY KEY NOT NULL,
    project_id TEXT NOT NULL REFERENCES projects(id),
    server TEXT NOT NULL,
    task_id INTEGER NOT NULL CHECK (task_id > 0),
    mapping TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 0),
    UNIQUE (server, task_id)
);
CREATE TABLE cvat_sync_revisions (
    id TEXT PRIMARY KEY NOT NULL,
    binding_id TEXT NOT NULL REFERENCES cvat_sync_bindings(id),
    ordinal INTEGER NOT NULL CHECK (ordinal > 0),
    source_sha256 TEXT NOT NULL,
    source_json TEXT NOT NULL,
    review_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (binding_id, ordinal)
);
CREATE TABLE cvat_sync_baselines (
    id TEXT PRIMARY KEY NOT NULL,
    binding_id TEXT NOT NULL REFERENCES cvat_sync_bindings(id),
    media_id TEXT NOT NULL REFERENCES media_assets(id),
    annotations TEXT NOT NULL,
    UNIQUE (binding_id, media_id)
);
