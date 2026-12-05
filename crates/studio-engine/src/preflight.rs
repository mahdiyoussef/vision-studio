use std::path::Path;

use super::{migration::has_class_mappings, parse_shape, Result, Workspace};

pub struct PreflightReport {
    pub projects: u64,
    pub classes: u64,
    pub media: u64,
    pub annotations: u64,
    pub issues: Vec<PreflightIssue>,
}

pub struct PreflightIssue {
    pub entity: String,
    pub id: String,
    pub detail: String,
}

impl Workspace {
    /// Checks legacy SQLite data within a single read snapshot.
    pub fn preflight(&self) -> Result<PreflightReport> {
        let snapshot = self.db.unchecked_transaction()?;
        let report = self.preflight_snapshot(&snapshot)?;
        snapshot.commit()?;
        Ok(report)
    }

    pub(super) fn preflight_snapshot(&self, db: &rusqlite::Connection) -> Result<PreflightReport> {
        let mut report = db.query_row(
            "SELECT (SELECT count(*) FROM projects),
                    (SELECT count(*) FROM project_classes),
                    (SELECT count(*) FROM media_assets),
                    (SELECT count(*) FROM annotations)",
            [],
            |row| {
                Ok(PreflightReport {
                    projects: row.get(0)?,
                    classes: row.get(1)?,
                    media: row.get(2)?,
                    annotations: row.get(3)?,
                    issues: Vec::new(),
                })
            },
        )?;

        {
            let mut query = db.prepare(
                "SELECT 'project', p.id, 'Owner does not exist'
                   FROM projects p LEFT JOIN users u ON u.id = p.user_id WHERE u.id IS NULL
                 UNION ALL
                 SELECT 'class', c.id, 'Project does not exist'
                   FROM project_classes c LEFT JOIN projects p ON p.id = c.project_id WHERE p.id IS NULL
                 UNION ALL
                 SELECT 'asset', m.id, 'Project does not exist'
                   FROM media_assets m LEFT JOIN projects p ON p.id = m.project_id WHERE p.id IS NULL
                 UNION ALL
                 SELECT 'annotation', a.id, 'Asset or class is missing, or class belongs to a different project'
                   FROM annotations a LEFT JOIN media_assets m ON m.id = a.media_id
                   LEFT JOIN project_classes c ON c.id = a.project_class_id AND c.project_id = m.project_id
                   WHERE m.id IS NULL OR c.id IS NULL
                 ORDER BY 1, 2",
            )?;
            let mut rows = query.query([])?;
            while let Some(row) = rows.next()? {
                report.issues.push(PreflightIssue {
                    entity: row.get(0)?,
                    id: row.get(1)?,
                    detail: row.get(2)?,
                });
            }
        }

        {
            let mut query = db.prepare("SELECT id, file_path FROM media_assets ORDER BY id")?;
            let mut rows = query.query([])?;
            while let Some(row) = rows.next()? {
                let value: String = row.get(1)?;
                let path = Path::new(&value);
                if let Err(error) = self.asset_path(path) {
                    let mut detail = format!("{value}: {error}");
                    if path.is_absolute() {
                        detail.push_str(". Check whether the legacy path needs remapping");
                    }
                    report.issues.push(PreflightIssue {
                        entity: "asset".into(),
                        id: row.get(0)?,
                        detail,
                    });
                }
            }
        }

        {
            let mut query = db.prepare(
                "SELECT id, annotation_type, coordinates, bbox FROM annotations ORDER BY id",
            )?;
            let mut rows = query.query([])?;
            while let Some(row) = rows.next()? {
                let kind: String = row.get(1)?;
                let coordinates: Option<String> = row.get(2)?;
                let bbox: Option<String> = row.get(3)?;
                if parse_shape(
                    &kind,
                    coordinates.as_deref().unwrap_or_default(),
                    bbox.as_deref().unwrap_or_default(),
                )
                .is_none()
                {
                    report.issues.push(PreflightIssue {
                        entity: "annotation".into(),
                        id: row.get(0)?,
                        detail: format!("Unsupported or invalid {kind} geometry"),
                    });
                }
            }
        }

        if has_class_mappings(db)? {
            let mut query = db.prepare(
                "WITH RECURSIVE chain(source, target) AS (
                    SELECT id, target_id FROM class_mappings WHERE target_id IS NOT NULL
                    UNION
                    SELECT chain.source, mapping.target_id
                    FROM chain JOIN class_mappings mapping ON mapping.id = chain.target
                    WHERE mapping.target_id IS NOT NULL
                )
                SELECT mapping.id, 'Source or replacement is missing or belongs to a different project'
                FROM class_mappings mapping
                LEFT JOIN project_classes source ON source.id = mapping.id
                LEFT JOIN project_classes target ON target.id = mapping.target_id
                WHERE source.id IS NULL OR (
                    mapping.target_id IS NOT NULL
                    AND (target.id IS NULL OR source.project_id <> target.project_id)
                )
                UNION ALL
                SELECT mapping.id, 'A retired label still has annotations'
                FROM class_mappings mapping WHERE EXISTS (
                    SELECT 1 FROM annotations a WHERE a.project_class_id = mapping.id
                )
                UNION ALL
                SELECT source, 'Label replacement chain contains a cycle'
                FROM chain WHERE source = target
                ORDER BY 1, 2",
            )?;
            let issues = query.query_map([], |row| {
                Ok(PreflightIssue {
                    entity: "class mapping".into(),
                    id: row.get(0)?,
                    detail: row.get(1)?,
                })
            })?;
            for issue in issues {
                report.issues.push(issue?);
            }
        }

        Ok(report)
    }
}
