CREATE TABLE users (
    id TEXT PRIMARY KEY NOT NULL,
    email TEXT NOT NULL UNIQUE,
    username TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE projects (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    task_type TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, name)
);
CREATE TABLE project_classes (
    id TEXT PRIMARY KEY NOT NULL,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    color TEXT NOT NULL
);
CREATE TABLE media_assets (
    id TEXT PRIMARY KEY NOT NULL,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    width INTEGER,
    height INTEGER,
    annotation_status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE annotations (
    id TEXT PRIMARY KEY NOT NULL,
    media_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
    project_class_id TEXT NOT NULL REFERENCES project_classes(id) ON DELETE CASCADE,
    annotation_type TEXT NOT NULL,
    coordinates TEXT NOT NULL,
    bbox TEXT NOT NULL,
    area REAL NOT NULL,
    is_model_generated INTEGER NOT NULL CHECK (is_model_generated IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX project_classes_by_project ON project_classes(project_id);
CREATE INDEX media_by_project ON media_assets(project_id);
CREATE INDEX annotations_by_media ON annotations(media_id);
CREATE INDEX annotations_by_class ON annotations(project_class_id);
