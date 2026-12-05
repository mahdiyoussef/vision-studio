CREATE TABLE class_mappings (
    id TEXT PRIMARY KEY NOT NULL REFERENCES project_classes(id) ON DELETE CASCADE,
    target_id TEXT REFERENCES project_classes(id),
    annotation_count INTEGER NOT NULL CHECK (annotation_count >= 0),
    created_at TEXT NOT NULL,
    CHECK (target_id IS NULL OR target_id <> id),
    CHECK (target_id IS NOT NULL OR annotation_count = 0)
);
