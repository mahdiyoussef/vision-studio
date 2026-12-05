use std::error::Error;
use std::path::{Path, PathBuf};

use image::{GenericImageView, ImageReader, Limits};
use rusqlite::{Connection, OpenFlags};
use serde::Deserialize;

mod class_mappings;
pub mod cvat;
mod ingestion;
mod migration;
mod preflight;
mod projects;
mod python_jobs;
pub use class_mappings::ClassChange;
pub use cvat::{
    CvatFrameMapping, CvatSnapshot, CvatSyncPlan, CvatSyncResult, FrameReview, SyncAnnotation,
    SyncDecision, SyncResolution, SyncWarning,
};
pub use ingestion::{
    prepare_media_import, scan_media_folder, ImportReport, ImportResult, MediaCandidate,
    MediaImportPlan, MediaScan, MediaScanOutcome,
};
pub use migration::{create_workspace, export_postgres, import_bundle, preflight_postgres};
pub use preflight::{PreflightIssue, PreflightReport};
pub use python_jobs::{
    PythonJobClient, PythonJobReference, PythonTrainingJob, TrainingJobCancelResponse,
    TrainingJobEventBatch, TrainingJobRequest,
};
pub use projects::{ProjectClass, ProjectTemplate};

pub type Result<T> = std::result::Result<T, Box<dyn Error + Send + Sync>>;

pub struct Project {
    pub id: String,
    pub name: String,
    pub task_type: String,
    pub image_count: u64,
}

#[derive(Clone)]
pub struct Media {
    pub id: String,
    pub filename: String,
    pub status: String,
    file_path: PathBuf,
}

#[derive(Clone, Copy, Debug, Deserialize)]
pub struct Point {
    pub x: f32,
    pub y: f32,
}

#[derive(Clone, Debug)]
pub enum Shape {
    Box { min: Point, max: Point },
    Polygon(Vec<Point>),
}

#[derive(Clone)]
pub struct Annotation {
    pub label: String,
    pub model_generated: bool,
    pub shape: Shape,
}

pub struct Preview {
    pub source_size: [f32; 2],
    pub size: [usize; 2],
    pub rgba: Vec<u8>,
    pub annotations: Vec<Annotation>,
    pub skipped_annotations: usize,
}

pub struct Workspace {
    root: PathBuf,
    db: Connection,
}

impl Workspace {
    pub fn open(root: &Path) -> Result<Self> {
        let root = root.canonicalize()?;
        let db = Connection::open_with_flags(
            root.join("vision_studio.db"),
            OpenFlags::SQLITE_OPEN_READ_ONLY,
        )?;
        Ok(Self { root, db })
    }

    pub fn root(&self) -> &Path {
        &self.root
    }

    pub fn projects(&self) -> Result<Vec<Project>> {
        let mut query = self.db.prepare(
            "SELECT p.id, p.name, p.task_type, count(m.id)
             FROM projects p LEFT JOIN media_assets m
               ON m.project_id = p.id AND m.mime_type LIKE 'image/%'
             GROUP BY p.id, p.name, p.task_type
             ORDER BY p.name COLLATE NOCASE, p.id",
        )?;
        let rows = query.query_map([], |row| {
            Ok(Project {
                id: row.get(0)?,
                name: row.get(1)?,
                task_type: row.get(2)?,
                image_count: row.get(3)?,
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn images(&self, project_id: &str) -> Result<Vec<Media>> {
        let mut query = self.db.prepare(
            "SELECT id, filename, annotation_status, file_path FROM media_assets
             WHERE project_id = ?1 AND mime_type LIKE 'image/%'
             ORDER BY filename COLLATE NOCASE, id",
        )?;
        let rows = query.query_map([project_id], |row| {
            Ok(Media {
                id: row.get(0)?,
                filename: row.get(1)?,
                status: row.get(2)?,
                file_path: PathBuf::from(row.get::<_, String>(3)?),
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    pub fn preview(&self, media: &Media) -> Result<Preview> {
        let path = self.asset_path(&media.file_path)?;
        let mut reader = ImageReader::open(path)?.with_guessed_format()?;
        reader.limits(image_limits());
        let image = reader.decode()?;
        let (width, height) = image.dimensions();
        let thumb = if width > 1600 || height > 1600 {
            image.thumbnail(1600, 1600).into_rgba8()
        } else {
            image.into_rgba8()
        };

        let mut query = self.db.prepare(
            "SELECT a.annotation_type, a.coordinates, a.bbox, c.name, a.is_model_generated
             FROM annotations a JOIN project_classes c ON c.id = a.project_class_id
             WHERE a.media_id = ?1 ORDER BY a.id",
        )?;
        let rows = query.query_map([&media.id], |row| {
            let kind: String = row.get(0)?;
            let coordinates: String = row.get(1)?;
            let bbox: String = row.get(2)?;
            let Some(shape) = parse_shape(&kind, &coordinates, &bbox) else {
                return Ok(None);
            };
            Ok(Some(Annotation {
                label: row.get(3)?,
                model_generated: row.get(4)?,
                shape,
            }))
        })?;

        let mut annotations = Vec::new();
        let mut skipped_annotations = 0;
        for row in rows {
            match row? {
                Some(annotation) => annotations.push(annotation),
                None => skipped_annotations += 1,
            }
        }

        Ok(Preview {
            source_size: [width as f32, height as f32],
            size: [thumb.width() as usize, thumb.height() as usize],
            rgba: thumb.into_raw(),
            annotations,
            skipped_annotations,
        })
    }

    fn asset_path(&self, stored_path: &Path) -> Result<PathBuf> {
        let storage = self.root.join("storage").canonicalize()?;
        let path = self.root.join(stored_path).canonicalize()?;
        if !path.starts_with(storage) {
            return Err("Asset path is outside this workspace's storage directory".into());
        }
        if !path.is_file() {
            return Err("Asset path does not point to a file".into());
        }
        Ok(path)
    }
}

fn image_limits() -> Limits {
    let mut limits = Limits::default();
    limits.max_image_width = Some(16_384);
    limits.max_image_height = Some(16_384);
    limits.max_alloc = Some(256 * 1024 * 1024);
    limits
}

#[derive(Deserialize)]
struct Bounds {
    x: f32,
    y: f32,
    w: f32,
    h: f32,
}

#[derive(Deserialize)]
struct Polygon {
    points: Vec<Vertex>,
}

#[derive(Deserialize)]
#[serde(untagged)]
enum Vertex {
    Named(Point),
    Pair([f32; 2]),
}

fn parse_shape(kind: &str, coordinates: &str, bbox: &str) -> Option<Shape> {
    match kind {
        "box" => {
            let Bounds { x, y, w, h } = serde_json::from_str(bbox).ok()?;
            let right = x + w;
            let bottom = y + h;
            (w > 0.0 && h > 0.0 && right.is_finite() && bottom.is_finite()).then_some(Shape::Box {
                min: Point { x, y },
                max: Point {
                    x: right,
                    y: bottom,
                },
            })
        }
        "polygon" => {
            let Polygon { points } = serde_json::from_str(coordinates).ok()?;
            if points.len() < 3 {
                return None;
            }
            let vertices: Vec<Point> = points
                .into_iter()
                .map(|vertex| match vertex {
                    Vertex::Named(point) => point,
                    Vertex::Pair([x, y]) => Point { x, y },
                })
                .collect();
            vertices
                .iter()
                .all(|point| point.x.is_finite() && point.y.is_finite())
                .then_some(Shape::Polygon(vertices))
        }
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn previews_legacy_annotations_without_modifying_the_workspace() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path();
        fs::create_dir(root.join("storage"))?;
        image::RgbImage::new(32, 24).save(root.join("storage/sample.png"))?;

        let path = root.join("vision_studio.db");
        let db = Connection::open(&path)?;
        db.execute_batch(
            r#"CREATE TABLE users (id TEXT);
               CREATE TABLE projects (id TEXT, name TEXT, task_type TEXT, user_id TEXT);
               CREATE TABLE media_assets (id TEXT, project_id TEXT, filename TEXT,
                   annotation_status TEXT, file_path TEXT, mime_type TEXT);
               CREATE TABLE project_classes (id TEXT, name TEXT, project_id TEXT);
               CREATE TABLE annotations (id TEXT, media_id TEXT, project_class_id TEXT,
                   annotation_type TEXT, coordinates TEXT, bbox TEXT, is_model_generated BOOLEAN);
               INSERT INTO users VALUES ('owner');
               INSERT INTO projects VALUES ('p', 'Fixture', 'detection', 'owner');
               INSERT INTO media_assets VALUES
                   ('image', 'p', 'sample.png', 'completed', 'storage/sample.png', 'image/png'),
                   ('video', 'p', 'clip.mp4', 'unannotated', 'storage/clip.mp4', 'video/mp4'),
                   ('outside', 'missing', 'outside.png', 'unannotated', 'outside.png', 'image/png');
               INSERT INTO project_classes VALUES ('c', 'Car', 'p'), ('wrong', 'Truck', 'missing');
               INSERT INTO annotations VALUES
                   ('a', 'image', 'c', 'box', '{}', '{"x":1,"y":2,"w":3,"h":4}', 0),
                   ('b', 'image', 'c', 'polygon', '{"points":[{"x":1,"y":2},[4,2],[3,6]]}', '{}', 1),
                   ('c', 'image', 'c', 'polygon', '{"points":[]}', '{}', 0),
                   ('d', 'missing', 'wrong', 'box', '{}', '{"x":1,"y":2,"w":3,"h":4}', 0);"#,
        )?;
        drop(db);
        fs::write(root.join("outside.png"), b"outside managed storage")?;

        let original = fs::read(&path)?;
        let workspace = Workspace::open(root)?;
        let projects = workspace.projects()?;
        assert_eq!(projects.len(), 1);
        assert_eq!(projects[0].image_count, 1);
        let images = workspace.images(&projects[0].id)?;
        assert_eq!(images.len(), 1);
        let preview = workspace.preview(&images[0])?;
        assert_eq!(preview.size, [32, 24]);
        assert_eq!(preview.annotations.len(), 2);
        assert_eq!(preview.skipped_annotations, 1);
        assert!(
            matches!(preview.annotations[0].shape, Shape::Box { max, .. } if max.x == 4.0 && max.y == 6.0)
        );
        assert!(
            matches!(&preview.annotations[1].shape, Shape::Polygon(vertices) if vertices[0].x == 1.0 && vertices[1].x == 4.0)
        );
        assert!(preview.annotations[1].model_generated);

        let report = workspace.preflight()?;
        assert_eq!(
            (
                report.projects,
                report.classes,
                report.media,
                report.annotations
            ),
            (1, 2, 3, 4)
        );
        for (id, expected) in [
            ("outside", "outside this workspace"),
            ("outside", "Project does not exist"),
            ("wrong", "Project does not exist"),
            ("video", "storage/clip.mp4"),
            ("c", "invalid polygon"),
            ("d", "Asset or class is missing"),
        ] {
            assert!(
                report
                    .issues
                    .iter()
                    .any(|issue| issue.id == id && issue.detail.contains(expected)),
                "missing preflight issue for {id}: {expected}",
            );
        }
        assert_eq!(report.issues.len(), 6);
        assert_eq!(fs::read(path)?, original);
        Ok(())
    }
}
