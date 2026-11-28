use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};

use crate::migration::{has_class_mappings, upgrade_to_class_mappings};
use crate::{ProjectClass, Result, Workspace};

#[derive(Debug, Eq, PartialEq)]
pub struct ClassChange {
    project_id: String,
    source: ProjectClass,
    target: Option<ProjectClass>,
    annotation_count: u64,
}

impl ClassChange {
    pub fn source(&self) -> &ProjectClass {
        &self.source
    }

    pub fn target(&self) -> Option<&ProjectClass> {
        self.target.as_ref()
    }

    pub fn annotation_count(&self) -> u64 {
        self.annotation_count
    }
}

impl Workspace {
    /// Previews a merge into an active class, or retirement without a replacement for an unused class.
    pub fn plan_class_change(
        &self,
        project_id: &str,
        source_id: &str,
        target_id: Option<&str>,
    ) -> Result<ClassChange> {
        let snapshot = self.db.unchecked_transaction()?;
        let plan = plan_class_change(&snapshot, project_id, source_id, target_id)?;
        snapshot.commit()?;
        Ok(plan)
    }

    /// Applies the confirmed plan, preserving the original class record and every annotation ID.
    pub fn apply_class_change(&self, plan: &ClassChange) -> Result<()> {
        let mut db = self.project_writer()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let current = plan_class_change(
            &tx,
            &plan.project_id,
            &plan.source.id,
            plan.target.as_ref().map(|target| target.id.as_str()),
        )?;
        if current != *plan {
            return Err("The labels or annotation count changed. Open the command again to review the updated mapping.".into());
        }

        if !has_class_mappings(&tx)? {
            upgrade_to_class_mappings(&tx)?;
        }
        let source = &plan.source.id;
        let target = plan.target.as_ref().map(|class| &class.id);
        if let Some(target) = target {
            let changed = tx.execute(
                "UPDATE annotations SET project_class_id = ?1, updated_at = CURRENT_TIMESTAMP
                 WHERE project_class_id = ?2",
                params![target, source],
            )?;
            if changed as u64 != plan.annotation_count {
                return Err("Could not move all annotations. No label changes were saved.".into());
            }
        }
        tx.execute(
            "INSERT INTO class_mappings (id, target_id, annotation_count, created_at)
             VALUES (?1, ?2, ?3, CURRENT_TIMESTAMP)",
            params![source, target, plan.annotation_count],
        )?;
        tx.execute(
            "UPDATE projects SET updated_at = CURRENT_TIMESTAMP WHERE id = ?1",
            [&plan.project_id],
        )?;
        tx.commit()?;
        Ok(())
    }
}

fn plan_class_change(
    db: &Connection,
    project_id: &str,
    source_id: &str,
    target_id: Option<&str>,
) -> Result<ClassChange> {
    if target_id == Some(source_id) {
        return Err("Choose a different label as the replacement.".into());
    }
    let has_mappings = has_class_mappings(db)?;
    let source = active_class(db, project_id, source_id, has_mappings)?;
    let target = target_id
        .map(|id| active_class(db, project_id, id, has_mappings))
        .transpose()?;
    let (annotation_count, in_project): (u64, u64) = db.query_row(
        "SELECT count(*), count(CASE WHEN m.project_id = ?2 THEN 1 END)
         FROM annotations a LEFT JOIN media_assets m ON m.id = a.media_id
         WHERE a.project_class_id = ?1",
        params![source_id, project_id],
        |row| Ok((row.get(0)?, row.get(1)?)),
    )?;
    if annotation_count != in_project {
        return Err("Some annotations point outside the selected project. Run workspace preflight and repair the links before merging.".into());
    }
    if target.is_none() {
        if annotation_count != 0 {
            return Err(
                "This label is in use. Choose a replacement to merge its annotations.".into(),
            );
        }
        let available = active_filter(has_mappings);
        let has_other: bool = db.query_row(
            &format!("SELECT EXISTS(SELECT 1 FROM project_classes WHERE project_id = ?1 AND id <> ?2 {available})"),
            params![project_id, source_id],
            |row| row.get(0),
        )?;
        if !has_other {
            return Err("Keep at least one active label in the project.".into());
        }
    }
    Ok(ClassChange {
        project_id: project_id.into(),
        source,
        target,
        annotation_count,
    })
}

pub(crate) fn active_class(
    db: &Connection,
    project_id: &str,
    id: &str,
    has_mappings: bool,
) -> Result<ProjectClass> {
    let available = active_filter(has_mappings);
    db.query_row(
        &format!("SELECT name FROM project_classes WHERE id = ?1 AND project_id = ?2 {available}"),
        params![id, project_id],
        |row| {
            Ok(ProjectClass {
                id: id.into(),
                name: row.get(0)?,
            })
        },
    )
    .optional()?
    .ok_or_else(|| "The label is no longer active in this project.".into())
}

pub(crate) fn active_filter(has_mappings: bool) -> &'static str {
    if has_mappings {
        "AND NOT EXISTS (SELECT 1 FROM class_mappings WHERE id = project_classes.id)"
    } else {
        ""
    }
}
