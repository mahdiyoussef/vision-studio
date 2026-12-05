use rusqlite::{params, Connection, OpenFlags, TransactionBehavior};

use crate::migration::{
    has_class_mappings, has_sync, APPLICATION_ID, DATABASE, FIRST_VERSION, VERSION,
};
use crate::{Result, Workspace};

const LOCAL_OWNER: &str = "visionstudio-local-workspace";
const LOCAL_EMAIL: &str = "local@visionstudio.invalid";
const COLORS: &[&str] = &[
    "#44c7a5", "#f8b068", "#80a8f8", "#eb89a6", "#b7aaed", "#e9ce67",
];

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum ProjectTemplate {
    #[default]
    Detection,
    Segmentation,
    Classification,
}

impl ProjectTemplate {
    pub const ALL: [Self; 3] = [Self::Detection, Self::Segmentation, Self::Classification];

    pub fn task_type(self) -> &'static str {
        match self {
            Self::Detection => "detection",
            Self::Segmentation => "segmentation",
            Self::Classification => "classification",
        }
    }

    pub fn title(self) -> &'static str {
        match self {
            Self::Detection => "Object detection",
            Self::Segmentation => "Instance segmentation",
            Self::Classification => "Image classification",
        }
    }

    pub fn hint(self) -> &'static str {
        match self {
            Self::Detection => "Draw a box around each object.",
            Self::Segmentation => "Trace the outline of each object.",
            Self::Classification => "Assign a label to the whole image.",
        }
    }

    pub fn sample_labels(self) -> &'static [&'static str] {
        match self {
            Self::Detection => &["Person", "Vehicle"],
            Self::Segmentation => &["Leaf", "Stem"],
            Self::Classification => &["Accepted", "Needs review"],
        }
    }
}

#[derive(Debug, Eq, PartialEq)]
pub struct ProjectClass {
    pub id: String,
    pub name: String,
}

impl Workspace {
    pub fn can_edit_projects(&self) -> Result<bool> {
        is_managed(&self.db)
    }

    pub fn project_classes(&self, project_id: &str) -> Result<Vec<ProjectClass>> {
        let available = crate::class_mappings::active_filter(has_class_mappings(&self.db)?);
        let mut query = self.db.prepare(&format!(
            "SELECT id, name FROM project_classes WHERE project_id = ?1 {available}
             ORDER BY name COLLATE NOCASE, id",
        ))?;
        let rows = query.query_map([project_id], |row| {
            Ok(ProjectClass {
                id: row.get(0)?,
                name: row.get(1)?,
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// Creates the project and its initial labels together, returning the stable project ID.
    pub fn create_project(
        &self,
        name: &str,
        template: ProjectTemplate,
        labels: &[&str],
    ) -> Result<String> {
        let name = valid_name(name, "Project")?;
        if labels.is_empty() || labels.len() > 100 {
            return Err("Provide between 1 and 100 label names.".into());
        }
        let mut names = std::collections::HashSet::new();
        let labels = labels
            .iter()
            .map(|label| {
                let label = valid_name(label, "Label")?;
                if !names.insert(label.to_lowercase()) {
                    return Err(format!("Label names must be unique: {label}").into());
                }
                Ok(label)
            })
            .collect::<Result<Vec<_>>>()?;

        let mut db = self.project_writer()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        tx.execute(
            "INSERT INTO users (id, email, username, created_at)
             VALUES (?1, ?2, ?1, CURRENT_TIMESTAMP) ON CONFLICT(id) DO NOTHING",
            params![LOCAL_OWNER, LOCAL_EMAIL],
        )?;
        let local_owner: bool = tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM users WHERE id = ?1 AND email = ?2 AND username = ?1)",
            params![LOCAL_OWNER, LOCAL_EMAIL],
            |row| row.get(0),
        )?;
        if !local_owner {
            return Err("The local workspace account conflicts with an imported account.".into());
        }
        if contains_name(&tx, "SELECT name FROM projects", [], name)? {
            return Err(format!("A project named {name} already exists.").into());
        }
        let id = new_id(&tx)?;
        tx.execute(
            "INSERT INTO projects (id, user_id, name, task_type, created_at, updated_at)
             VALUES (?1, ?2, ?3, ?4, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            params![id, LOCAL_OWNER, name, template.task_type()],
        )?;
        for (index, label) in labels.into_iter().enumerate() {
            tx.execute(
                "INSERT INTO project_classes (id, project_id, name, color) VALUES (?1, ?2, ?3, ?4)",
                params![new_id(&tx)?, id, label, COLORS[index % COLORS.len()]],
            )?;
        }
        tx.commit()?;
        Ok(id)
    }

    /// Changes the label text without changing the class ID used by annotations.
    pub fn rename_class(&self, project_id: &str, class_id: &str, name: &str) -> Result<()> {
        let name = valid_name(name, "Label")?;
        let mut db = self.project_writer()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        if contains_name(
            &tx,
            "SELECT name FROM project_classes WHERE project_id = ?1 AND id <> ?2",
            [project_id, class_id],
            name,
        )? {
            return Err(format!("A label named {name} already exists in this project.").into());
        }
        crate::class_mappings::active_class(&tx, project_id, class_id, has_class_mappings(&tx)?)?;
        tx.execute(
            "UPDATE project_classes SET name = ?1 WHERE id = ?2 AND project_id = ?3",
            params![name, class_id, project_id],
        )?;
        tx.execute(
            "UPDATE projects SET updated_at = CURRENT_TIMESTAMP WHERE id = ?1",
            [project_id],
        )?;
        tx.commit()?;
        Ok(())
    }

    pub(crate) fn project_writer(&self) -> Result<Connection> {
        let read_only = || {
            "This workspace is read-only. Create a Rust workspace or import a legacy workspace into a new folder."
        };
        if !self.can_edit_projects()? {
            return Err(read_only().into());
        }
        let file = self.root.join(DATABASE);
        if !std::fs::symlink_metadata(&file)?.is_file() {
            return Err("A writable Rust catalog must be a regular file in its workspace.".into());
        }
        let db = Connection::open_with_flags(
            file,
            OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_NOFOLLOW,
        )?;
        if !is_managed(&db)? {
            return Err(read_only().into());
        }
        db.pragma_update(None, "trusted_schema", false)?;
        db.pragma_update(None, "foreign_keys", true)?;
        Ok(db)
    }

    /// Creates a new annotation on a media asset, returning the stable annotation ID.
    pub fn create_annotation(
        &self,
        project_id: &str,
        media_id: &str,
        class_id: &str,
        annotation_type: &str,
        coordinates: &str,
        bbox: &str,
        area: f64,
        is_model_generated: bool,
    ) -> Result<String> {
        let media = self
            .images(project_id)?
            .into_iter()
            .find(|m| m.id == media_id)
            .ok_or("The media asset does not exist in this project.")?;
        if media.file_path.is_absolute() {
            return Err("Cannot annotate an asset whose path is outside workspace storage.".into());
        }
        crate::class_mappings::active_class(
            &self.db,
            project_id,
            class_id,
            has_class_mappings(&self.db)?,
        )?;
        let mut db = self.project_writer()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let id = new_id(&tx)?;
        tx.execute(
            "INSERT INTO annotations (id, media_id, project_class_id, annotation_type, coordinates, bbox, area, is_model_generated, created_at, updated_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            params![id, media_id, class_id, annotation_type, coordinates, bbox, area, is_model_generated],
        )?;
        tx.execute(
            "UPDATE media_assets SET annotation_status = 'in_progress' WHERE id = ?1",
            [media_id],
        )?;
        tx.execute(
            "UPDATE projects SET updated_at = CURRENT_TIMESTAMP WHERE id = ?1",
            [project_id],
        )?;
        tx.commit()?;
        Ok(id)
    }

    /// Replaces an existing annotation's geometry and class, preserving its ID.
    pub fn update_annotation(
        &self,
        annotation_id: &str,
        class_id: &str,
        annotation_type: &str,
        coordinates: &str,
        bbox: &str,
        area: f64,
        is_model_generated: bool,
    ) -> Result<()> {
        let project_id = self.project_of_annotation(annotation_id)?;
        crate::class_mappings::active_class(
            &self.db,
            &project_id,
            class_id,
            has_class_mappings(&self.db)?,
        )?;
        let mut db = self.project_writer()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let changed = tx.execute(
            "UPDATE annotations SET project_class_id = ?1, annotation_type = ?2, coordinates = ?3,
             bbox = ?4, area = ?5, is_model_generated = ?6, updated_at = CURRENT_TIMESTAMP
             WHERE id = ?7",
            params![class_id, annotation_type, coordinates, bbox, area, is_model_generated, annotation_id],
        )?;
        if changed == 0 {
            return Err("The annotation no longer exists.".into());
        }
        tx.execute(
            "UPDATE media_assets SET annotation_status = 'in_progress'
             WHERE id = (SELECT media_id FROM annotations WHERE id = ?1)",
            [annotation_id],
        )?;
        tx.commit()?;
        Ok(())
    }

    /// Deletes an annotation by ID.
    pub fn delete_annotation(&self, annotation_id: &str) -> Result<()> {
        let project_id = self.project_of_annotation(annotation_id)?;
        let media_id = self.media_of_annotation(annotation_id)?;
        let mut db = self.project_writer()?;
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let changed = tx.execute("DELETE FROM annotations WHERE id = ?1", [annotation_id])?;
        if changed == 0 {
            return Err("The annotation no longer exists.".into());
        }
        let remaining: u64 = tx.query_row(
            "SELECT count(*) FROM annotations WHERE media_id = ?1",
            [&media_id],
            |row| row.get(0),
        )?;
        tx.execute(
            "UPDATE media_assets SET annotation_status = CASE WHEN ?1 > 0 THEN 'in_progress' ELSE 'unannotated' END WHERE id = ?2",
            params![remaining, media_id],
        )?;
        tx.execute(
            "UPDATE projects SET updated_at = CURRENT_TIMESTAMP WHERE id = ?1",
            [project_id],
        )?;
        tx.commit()?;
        Ok(())
    }

    fn project_of_annotation(&self, annotation_id: &str) -> Result<String> {
        let mut query = self.db.prepare(
            "SELECT p.id FROM annotations a
             JOIN media_assets m ON m.id = a.media_id
             JOIN projects p ON p.id = m.project_id
             WHERE a.id = ?1",
        )?;
        query
            .query_row([annotation_id], |row| row.get(0))
            .map_err(|_| "The annotation does not exist.".into())
    }

    fn media_of_annotation(&self, annotation_id: &str) -> Result<String> {
        let mut query = self.db.prepare("SELECT media_id FROM annotations WHERE id = ?1")?;
        query
            .query_row([annotation_id], |row| row.get(0))
            .map_err(|_| "The annotation does not exist.".into())
    }
}

fn is_managed(db: &Connection) -> Result<bool> {
    let id: u32 = db.pragma_query_value(None, "application_id", |row| row.get(0))?;
    let version: u32 = db.pragma_query_value(None, "user_version", |row| row.get(0))?;
    Ok(id == APPLICATION_ID
        && (FIRST_VERSION..=VERSION).contains(&version)
        && has_class_mappings(db)? == (version >= 2)
        && has_sync(db)? == (version >= 3))
}

fn valid_name<'a>(value: &'a str, kind: &str) -> Result<&'a str> {
    let value = value.trim();
    if value.is_empty() || value.chars().count() > 100 || value.chars().any(char::is_control) {
        return Err(format!(
            "{kind} names must contain 1 to 100 characters and no control characters."
        )
        .into());
    }
    Ok(value)
}

fn new_id(db: &Connection) -> rusqlite::Result<String> {
    db.query_row("SELECT lower(hex(randomblob(16)))", [], |row| row.get(0))
}

fn contains_name(
    db: &Connection,
    sql: &str,
    params: impl rusqlite::Params,
    name: &str,
) -> Result<bool> {
    let folded = name.to_lowercase();
    let mut query = db.prepare(sql)?;
    let mut rows = query.query(params)?;
    while let Some(row) = rows.next()? {
        if row.get::<_, String>(0)?.to_lowercase() == folded {
            return Ok(true);
        }
    }
    Ok(false)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::create_workspace;

    #[test]
    fn creates_projects_from_each_template_and_reopens_the_catalog() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("new workspace");
        create_workspace(&root)?;
        assert!(root.join("storage").is_dir());
        assert!(create_workspace(&root).is_err());
        let workspace = Workspace::open(&root)?;
        assert!(workspace.can_edit_projects()?);
        assert!(workspace.projects()?.is_empty());
        let mut expected = Vec::new();
        for template in ProjectTemplate::ALL {
            let id =
                workspace.create_project(template.title(), template, template.sample_labels())?;
            expected.push((id, template));
        }
        drop(workspace);

        let workspace = Workspace::open(&root)?;
        let projects = workspace.projects()?;
        assert_eq!(projects.len(), 3);
        for (id, template) in expected {
            let project = projects.iter().find(|project| project.id == id).unwrap();
            assert_eq!(project.task_type, template.task_type());
            assert_eq!(project.image_count, 0);
            let classes = workspace.project_classes(&id)?;
            assert_eq!(classes.len(), template.sample_labels().len());
            assert!(classes
                .iter()
                .all(|class| template.sample_labels().contains(&class.name.as_str())));
        }
        assert!(workspace.preflight()?.issues.is_empty());
        Ok(())
    }

    #[test]
    fn validates_input_and_rolls_back_when_saving_one_label_fails() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        create_workspace(&root)?;
        let workspace = Workspace::open(&root)?;
        let detection = ProjectTemplate::Detection;
        assert!(workspace.create_project(" ", detection, &["Car"]).is_err());
        assert!(workspace.create_project("cars", detection, &[]).is_err());
        assert!(workspace
            .create_project("cars", detection, &["École", " école "])
            .is_err());
        assert!(workspace
            .create_project("cars", detection, &["Ca\tr"])
            .is_err());

        let db = Connection::open(root.join(DATABASE))?;
        db.execute_batch(
            "CREATE TRIGGER fail_label BEFORE INSERT ON project_classes
             WHEN new.name = 'Fail' BEGIN SELECT RAISE(ABORT, 'Injected failure'); END;",
        )?;
        let err = workspace
            .create_project("cars", detection, &["Car", "Fail"])
            .unwrap_err();
        assert!(err.to_string().contains("Injected failure"));
        for table in ["projects", "project_classes", "users"] {
            let count: u32 = db.query_row(&format!("SELECT count(*) FROM {table}"), [], |row| {
                row.get(0)
            })?;
            assert_eq!(count, 0, "partial data in {table}");
        }
        workspace.create_project(" Cars ", detection, &["Car"])?;
        assert!(workspace
            .create_project("CARS", detection, &["Van"])
            .is_err());
        assert_eq!(workspace.projects()?[0].name, "Cars");
        Ok(())
    }
}
