use image::{metadata::Orientation, ImageFormat};
use rusqlite::{params, OptionalExtension, TransactionBehavior};
use sha2::{Digest, Sha256};

use super::*;
use crate::Workspace;

#[derive(Debug, Serialize)]
pub struct ImportReport {
    pub entries: Vec<ImportResult>,
    pub cancelled: bool,
}

#[derive(Debug, Serialize)]
#[serde(tag = "outcome", rename_all = "snake_case")]
pub enum ImportResult {
    Imported {
        relative_path: String,
        id: String,
    },
    AlreadyPresent {
        relative_path: String,
        id: String,
    },
    Skipped {
        relative_path: String,
        reason: &'static str,
    },
    Error {
        relative_path: String,
        detail: String,
    },
}

impl Workspace {
    /// Commits one image at a time. Reapplying the same plan skips identical completed files.
    pub fn import_media(
        &self,
        project: &str,
        plan: &MediaImportPlan,
        mut cancelled: impl FnMut() -> bool,
    ) -> Result<ImportReport> {
        let mut db = self.project_writer()?;
        let exists: bool = db.query_row(
            "SELECT EXISTS(SELECT 1 FROM projects WHERE id = ?1)",
            [project],
            |row| row.get(0),
        )?;
        if !exists {
            return Err("The selected project no longer exists.".into());
        }
        let storage = self.root.join("storage");
        if !fs::symlink_metadata(&storage)?.is_dir() {
            return Err("Workspace storage must be a directory inside the workspace.".into());
        }
        if !plan.archive && (plan.source.starts_with(&storage) || storage.starts_with(&plan.source))
        {
            return Err("Choose a source folder that is separate from workspace storage.".into());
        }
        let mut archive = plan
            .archive
            .then(|| open_archive(&plan.source))
            .transpose()?;
        let mut report = ImportReport {
            entries: Vec::new(),
            cancelled: false,
        };
        for entry in &plan.scan.entries {
            if cancelled() {
                report.cancelled = true;
                break;
            }
            let relative_path = entry.relative_path.clone();
            let outcome = match &entry.outcome {
                MediaScanOutcome::Ready {
                    sha256, byte_count, ..
                } => {
                    let staged = stage_image(
                        &storage,
                        &plan.source,
                        archive.as_mut(),
                        &relative_path,
                        sha256,
                        *byte_count,
                    );
                    if cancelled() {
                        report.cancelled = true;
                        break;
                    }
                    match staged.and_then(|image| image.commit(&mut db, project, &storage)) {
                        Ok((id, true)) => ImportResult::Imported { relative_path, id },
                        Ok((id, false)) => ImportResult::AlreadyPresent { relative_path, id },
                        Err(error) => ImportResult::Error {
                            relative_path,
                            detail: error.to_string(),
                        },
                    }
                }
                MediaScanOutcome::Skipped { reason } => ImportResult::Skipped {
                    relative_path,
                    reason,
                },
                MediaScanOutcome::Error { detail } => ImportResult::Error {
                    relative_path,
                    detail: detail.clone(),
                },
            };
            report.entries.push(outcome);
        }
        Ok(report)
    }
}

struct StagedImage {
    file: tempfile::NamedTempFile,
    relative: String,
    filename: String,
    digest: String,
    original_digest: String,
    format: ImageFormat,
    dimensions: (u32, u32),
}

fn stage_image(
    storage: &Path,
    source: &Path,
    archive: Option<&mut ZipArchive<File>>,
    relative: &str,
    expected_digest: &str,
    expected_count: u64,
) -> Result<StagedImage> {
    let path = Path::new(relative);
    let mut file = tempfile::NamedTempFile::new_in(storage)?;
    let (original_digest, count) = if let Some(archive) = archive {
        if !safe_archive_path(relative) {
            return Err("The ZIP path is no longer valid.".into());
        }
        let mut entry = archive.by_name(relative)?;
        if entry.is_symlink() || !entry.is_file() {
            return Err("The ZIP entry is no longer a regular file.".into());
        }
        spool_source(&mut entry, file.as_file_mut())?
    } else {
        let input = open_folder_entry(source, path)?;
        spool_source(input, file.as_file_mut())?
    };
    if original_digest != expected_digest || count != expected_count {
        return Err("The file changed since the scan. Scan the source again.".into());
    }
    let Some(mut decoded) = decode_image(BufReader::new(file.as_file_mut()), path)? else {
        return Err("This file is no longer a supported image.".into());
    };
    let dimensions = decoded.oriented_dimensions();
    let (format, digest, name) = if decoded.orientation == Orientation::NoTransforms {
        (decoded.format, original_digest.clone(), path.to_path_buf())
    } else {
        decoded.image.apply_orientation(decoded.orientation);
        let mut upright = tempfile::NamedTempFile::new_in(storage)?;
        decoded
            .image
            .write_to(upright.as_file_mut(), ImageFormat::Png)?;
        upright.as_file_mut().rewind()?;
        let (digest, _) = copy_and_digest(upright.as_file_mut(), io::sink())?;
        file = upright;
        (ImageFormat::Png, digest, path.with_extension("png"))
    };
    let filename = name
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or("Invalid image filename.")?;
    Ok(StagedImage {
        file,
        relative: portable_relative(path)?,
        filename: filename.into(),
        digest,
        original_digest,
        format,
        dimensions,
    })
}

fn open_folder_entry(root: &Path, relative: &Path) -> Result<File> {
    portable_relative(relative)?;
    if !fs::symlink_metadata(root)?.is_dir() {
        return Err("The source folder changed. Scan the source again.".into());
    }
    let mut path = root.to_owned();
    for component in relative.components() {
        path.push(component);
        if fs::symlink_metadata(&path)?.file_type().is_symlink() {
            return Err(
                "The source path now contains a symbolic link. Scan the source again.".into(),
            );
        }
    }
    if !fs::symlink_metadata(&path)?.is_file() {
        return Err("The source is no longer a regular file.".into());
    }
    Ok(File::open(path)?)
}

impl StagedImage {
    fn commit(
        self,
        db: &mut rusqlite::Connection,
        project: &str,
        storage: &Path,
    ) -> Result<(String, bool)> {
        // A JSON tuple separates the path, project, and original bytes.
        let key = serde_json::to_vec(&(project, &self.relative, &self.original_digest))?;
        let id = format!("ingest-v1-{:x}", Sha256::digest(key));
        let stored_path = format!("storage/{}", self.digest);
        let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
        let existing: Option<(String, String)> = tx
            .query_row(
                "SELECT project_id, file_path FROM media_assets WHERE id = ?1",
                [&id],
                |row| Ok((row.get(0)?, row.get(1)?)),
            )
            .optional()?;
        if existing
            .as_ref()
            .is_some_and(|(owner, path)| owner != project || path != &stored_path)
        {
            return Err("The import identity already points to a different asset.".into());
        }

        self.file.as_file().sync_all()?;
        let path = storage.join(&self.digest);
        match self.file.persist_noclobber(&path) {
            Ok(_) => {}
            Err(error) if error.error.kind() == io::ErrorKind::AlreadyExists => {
                if !fs::symlink_metadata(&path)?.is_file() {
                    return Err("The stored image path is not a regular file.".into());
                }
                if copy_and_digest(File::open(&path)?, io::sink())?.0 != self.digest {
                    return Err("A stored image has a checksum mismatch.".into());
                }
            }
            Err(error) => return Err(error.error.into()),
        }
        #[cfg(unix)]
        File::open(storage)?.sync_all()?;

        let inserted = existing.is_none();
        if inserted {
            tx.execute(
                "INSERT INTO media_assets
                 (id, project_id, filename, file_path, mime_type, width, height, annotation_status, created_at)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, 'unannotated', CURRENT_TIMESTAMP)",
                params![id, project, self.filename, stored_path, self.format.to_mime_type(),
                    self.dimensions.0, self.dimensions.1],
            )?;
            tx.execute(
                "UPDATE projects SET updated_at = CURRENT_TIMESTAMP WHERE id = ?1",
                [project],
            )?;
        }
        tx.commit()?;
        Ok((id, inserted))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::{codecs::jpeg::JpegEncoder, ImageEncoder, Rgb, RgbImage};
    use std::io::Write;
    use zip::{write::SimpleFileOptions, CompressionMethod, ZipWriter};

    fn workspace(fixture: &Path) -> Result<(Workspace, String)> {
        let root = fixture.join("workspace");
        crate::create_workspace(&root)?;
        let workspace = Workspace::open(&root)?;
        let project =
            workspace.create_project("Images", crate::ProjectTemplate::Detection, &["Item"])?;
        Ok((workspace, project))
    }

    #[test]
    fn cancelled_folder_import_resumes_without_duplicates_and_detects_changed_files() -> Result<()>
    {
        let fixture = tempfile::tempdir()?;
        let source = fixture.path().join("source");
        fs::create_dir(&source)?;
        let pixels = RgbImage::new(2, 3);
        for name in ["a.png", "b.png", "c.png"] {
            pixels.save(source.join(name))?;
        }
        fs::write(source.join("z.png"), b"broken")?;
        let (workspace, project) = workspace(fixture.path())?;
        assert!(prepare_media_import(&source, || true).is_err());
        let plan = prepare_media_import(&source, || false)?;
        let mut checks = 0;
        let stopped = workspace.import_media(&project, &plan, || {
            checks += 1;
            checks == 4
        })?;
        assert!(stopped.cancelled);
        assert!(
            matches!(&stopped.entries[..], [ImportResult::Imported { relative_path, .. }] if relative_path == "a.png")
        );
        assert_eq!(workspace.images(&project)?.len(), 1);
        assert_eq!(fs::read_dir(workspace.root().join("storage"))?.count(), 1);

        RgbImage::new(4, 2).save(source.join("b.png"))?;
        let restarted = Workspace::open(workspace.root())?;
        let outcomes = restarted.import_media(&project, &plan, || false)?;
        assert!(!outcomes.cancelled);
        assert!(matches!(&outcomes.entries[..], [
            ImportResult::AlreadyPresent { .. }, ImportResult::Error { detail, .. },
            ImportResult::Imported { .. }, ImportResult::Error { .. },
        ] if detail.contains("changed since the scan")));
        let new_plan = prepare_media_import(&source, || false)?;
        restarted.import_media(&project, &new_plan, || false)?;
        assert_eq!(workspace.images(&project)?.len(), 3);
        assert_eq!(fs::read_dir(workspace.root().join("storage"))?.count(), 2);
        assert!(workspace.preflight()?.issues.is_empty());
        Ok(())
    }

    #[test]
    fn import_retry_after_failed_database_write_reuses_the_published_image() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let source = fixture.path().join("source");
        fs::create_dir(&source)?;
        RgbImage::new(2, 3).save(source.join("a.png"))?;
        let (workspace, project) = workspace(fixture.path())?;
        let db = rusqlite::Connection::open(workspace.root().join("vision_studio.db"))?;
        db.execute_batch(
            "CREATE TRIGGER fail_import BEFORE INSERT ON media_assets
             BEGIN SELECT RAISE(ABORT, 'Injected import failure'); END;",
        )?;
        let plan = prepare_media_import(&source, || false)?;
        assert!(workspace.import_media("missing", &plan, || false).is_err());
        let first = workspace.import_media(&project, &plan, || false)?;
        assert!(
            matches!(&first.entries[..], [ImportResult::Error { detail, .. }] if detail.contains("Injected import failure"))
        );
        assert!(workspace.images(&project)?.is_empty());
        let storage = workspace.root().join("storage");
        assert_eq!(fs::read_dir(&storage)?.count(), 1);
        db.execute_batch("DROP TRIGGER fail_import")?;
        assert!(matches!(
            &workspace.import_media(&project, &plan, || false)?.entries[..],
            [ImportResult::Imported { .. }]
        ));
        assert_eq!(workspace.images(&project)?.len(), 1);
        assert_eq!(fs::read_dir(storage)?.count(), 1);
        Ok(())
    }

    #[test]
    fn zip_import_normalizes_rotated_pixels_and_preserves_annotation_coordinates() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let archive = fixture.path().join("photos.zip");
        let mut jpeg = Vec::new();
        let mut encoder = JpegEncoder::new(&mut jpeg);
        encoder.set_exif_metadata(vec![
            b'I', b'I', 42, 0, 8, 0, 0, 0, 1, 0, 0x12, 0x01, 3, 0, 1, 0, 0, 0, 6, 0, 0, 0, 0, 0, 0,
            0,
        ])?;
        let pixels = RgbImage::from_fn(3, 2, |x, y| Rgb([80 * x as u8, 120 * y as u8, 20]));
        encoder.write_image(pixels.as_raw(), 3, 2, image::ExtendedColorType::Rgb8)?;
        let mut zip = ZipWriter::new(File::create(&archive)?);
        let deflate = SimpleFileOptions::default().compression_method(CompressionMethod::Deflated);
        zip.start_file("photos/rotated.jpg", deflate)?;
        zip.write_all(&jpeg)?;
        zip.start_file("../outside.jpg", deflate)?;
        zip.write_all(&jpeg)?;
        zip.add_symlink("shortcut.jpg", "photos/rotated.jpg", deflate)?;
        zip.finish()?;

        let (workspace, project) = workspace(fixture.path())?;
        let plan = prepare_media_import(&archive, || false)?;
        assert!(
            matches!(&plan.scan().entries[0].outcome, MediaScanOutcome::Error { detail } if detail.contains("unsafe"))
        );
        assert!(matches!(
            &plan.scan().entries[2].outcome,
            MediaScanOutcome::Skipped { .. }
        ));
        let report = workspace.import_media(&project, &plan, || false)?;
        assert!(matches!(
            &report.entries[..],
            [
                ImportResult::Error { .. },
                ImportResult::Imported { .. },
                ImportResult::Skipped { .. }
            ]
        ));
        let images = workspace.images(&project)?;
        assert_eq!(images.len(), 1);
        let media = &images[0];
        assert_eq!(media.filename, "rotated.png");
        let class = &workspace.project_classes(&project)?[0].id;
        let db = rusqlite::Connection::open(workspace.root().join("vision_studio.db"))?;
        let catalog: (u32, u32, String) = db.query_row(
            "SELECT width, height, mime_type FROM media_assets WHERE id = ?1",
            [&media.id],
            |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
        )?;
        assert_eq!(catalog, (2, 3, "image/png".into()));
        db.execute(
            r#"INSERT INTO annotations VALUES ('label',?1,?2,'box','{}',
               '{"x":1,"y":2,"w":1,"h":1}',1,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"#,
            params![media.id, class],
        )?;
        let preview = workspace.preview(media)?;
        assert_eq!(preview.size, [2, 3]);
        assert_eq!(
            preview.rgba,
            image::load_from_memory(&jpeg)?
                .rotate90()
                .into_rgba8()
                .into_raw()
        );
        assert!(
            matches!(preview.annotations[0].shape, crate::Shape::Box { min, max }
            if (min.x, min.y, max.x, max.y) == (1.0, 2.0, 2.0, 3.0))
        );
        assert!(!fixture.path().join("outside.jpg").exists());
        assert!(workspace.preflight()?.issues.is_empty());

        let bundle = fixture.path().join("bundle");
        let restored = fixture.path().join("restored");
        workspace.export_bundle(&bundle)?;
        crate::import_bundle(&bundle, &restored)?;
        let restored = Workspace::open(&restored)?;
        assert!(
            matches!(&restored.import_media(&project, &plan, || false)?.entries[1],
            ImportResult::AlreadyPresent { id, .. } if id == &media.id)
        );
        let preview = restored.preview(&restored.images(&project)?[0])?;
        assert_eq!(preview.size, [2, 3]);
        assert_eq!(preview.annotations.len(), 1);
        Ok(())
    }

    #[test]
    fn refuses_ambiguous_names_in_zip_archives() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let archive = fixture.path().join("duplicate.zip");
        let mut zip = ZipWriter::new(std::io::Cursor::new(Vec::new()));
        for name in ["a.png", "b.png"] {
            zip.start_file(name, SimpleFileOptions::default())?;
            zip.write_all(b"fixture")?;
        }
        let mut bytes = zip.finish()?.into_inner();
        // Rename the second file in both ZIP headers to make the paths ambiguous.
        let offsets: Vec<_> = bytes
            .windows(5)
            .enumerate()
            .filter_map(|(offset, window)| (window == b"b.png").then_some(offset))
            .collect();
        assert_eq!(offsets.len(), 2);
        for offset in offsets {
            bytes[offset] = b'a';
        }
        fs::write(&archive, bytes)?;
        let error = prepare_media_import(&archive, || false).unwrap_err();
        assert!(error.to_string().contains("duplicate file names"));
        Ok(())
    }

    #[test]
    fn concurrent_retries_commit_only_one_record() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let source = fixture.path().join("source");
        fs::create_dir(&source)?;
        RgbImage::new(2, 3).save(source.join("a.png"))?;
        let (workspace, project) = workspace(fixture.path())?;
        let plan = prepare_media_import(&source, || false)?;
        let root = workspace.root();
        let (first, second) = std::thread::scope(|scope| {
            let apply = || Workspace::open(root)?.import_media(&project, &plan, || false);
            let one = scope.spawn(apply);
            let two = scope.spawn(apply);
            (one.join().unwrap(), two.join().unwrap())
        });
        let outcomes = [first?.entries.remove(0), second?.entries.remove(0)];
        assert!(outcomes
            .iter()
            .any(|entry| matches!(entry, ImportResult::Imported { .. })));
        assert!(outcomes
            .iter()
            .any(|entry| matches!(entry, ImportResult::AlreadyPresent { .. })));
        assert_eq!(workspace.images(&project)?.len(), 1);
        Ok(())
    }

    #[test]
    fn rejects_recursive_imports_from_workspace_storage() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let (workspace, project) = workspace(fixture.path())?;
        let storage = workspace.root().join("storage");
        RgbImage::new(2, 3).save(storage.join("a.png"))?;
        for source in [storage.as_path(), workspace.root()] {
            let plan = prepare_media_import(source, || false)?;
            let error = workspace
                .import_media(&project, &plan, || false)
                .unwrap_err();
            assert!(error
                .to_string()
                .contains("separate from workspace storage"));
        }
        assert!(workspace.images(&project)?.is_empty());
        Ok(())
    }
}
