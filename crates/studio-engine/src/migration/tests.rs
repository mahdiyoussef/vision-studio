use super::*;

fn legacy(root: &Path) -> Result<Workspace> {
    fs::create_dir_all(root.join(STORAGE))?;
    let image = root.join(STORAGE).join("image.png");
    image::RgbImage::new(32, 24).save(&image)?;
    let db = Connection::open(root.join(DATABASE))?;
    db.execute_batch(SCHEMA)?;
    db.execute_batch(
        r#"INSERT INTO users VALUES ('u', 'u@example.test', 'tester', '2024-01-01');
           INSERT INTO projects VALUES ('p', 'u', 'Project', 'detection', 'Description', '2024-01-01', '2024-01-02');
           INSERT INTO project_classes VALUES ('c', 'p', 'Car', '#abcdef');
           INSERT INTO media_assets VALUES
               ('a', 'p', 'duplicate.png', 'storage/image.png', 'image/png', 32, 24, 'unannotated', '2024-01-01'),
               ('b', 'p', 'image.png', 'storage/image.png', 'image/png', 32, 24, 'completed', '2024-01-01');
           INSERT INTO annotations VALUES ('label', 'b', 'c', 'box', '{"x":1,"y":2}', '{"x":1,"y":2,"w":3,"h":4}', 12, 1, '2024-01-01', '2024-01-02');
           CREATE TABLE training_runs (id TEXT);"#,
    )?;
    db.execute(
        "UPDATE media_assets SET file_path = ?1 WHERE id = 'b'",
        [image.to_str().unwrap()],
    )?;
    drop(db);
    Workspace::open(root)
}

#[test]
fn round_trip_preserves_catalog_ids_assets_and_labels() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let root = fixture.path().join("legacy");
    let bundle = fixture.path().join("bundle");
    let output = fixture.path().join("new workspace");
    let original = legacy(&root)?;
    let before = fs::read(root.join(DATABASE))?;
    let image = fs::read(root.join(STORAGE).join("image.png"))?;

    original.export_bundle(&bundle)?;
    assert_eq!(fs::read(root.join(DATABASE))?, before);
    assert_eq!(fs::read(root.join(STORAGE).join("image.png"))?, image);
    assert_eq!(fs::read_dir(bundle.join(STORAGE))?.count(), 1);

    drop(original);
    let rollback = fixture.path().join("legacy rollback");
    fs::rename(&root, &rollback)?;
    import_bundle(&bundle, &output)?;
    let reopened = Workspace::open(&output)?;
    let projects = reopened.projects()?;
    assert_eq!(projects[0].id, "p");
    assert_eq!(projects[0].image_count, 2);
    let images = reopened.images("p")?;
    assert_eq!(images[1].id, "b");
    assert!(images[1].file_path.is_relative());
    assert_eq!(images[0].file_path, images[1].file_path);
    assert_eq!(fs::read(output.join(&images[1].file_path))?, image);
    let preview = reopened.preview(&images[1])?;
    assert_eq!(preview.annotations[0].label, "Car");
    assert!(preview.annotations[0].model_generated);
    assert!(
        matches!(preview.annotations[0].shape, crate::Shape::Box { min, max }
        if min.x == 1.0 && min.y == 2.0 && max.x == 4.0 && max.y == 6.0)
    );
    let id: String = reopened
        .db
        .query_row("SELECT id FROM annotations", [], |row| row.get(0))?;
    assert_eq!(id, "label");
    let training_tables: u64 = reopened.db.query_row(
        "SELECT count(*) FROM sqlite_schema WHERE name = 'training_runs'",
        [],
        |row| row.get(0),
    )?;
    assert_eq!(training_tables, 0);
    assert_eq!(fs::read(rollback.join(DATABASE))?, before);
    fs::rename(rollback, &root)?;
    assert_eq!(Workspace::open(&root)?.projects()?[0].id, "p");
    Ok(())
}

#[test]
fn dirty_source_leaves_no_bundle_and_can_be_retried() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let root = fixture.path().join("legacy");
    let workspace = legacy(&root)?;
    let output = fixture.path().join("output");
    let asset = root.join(STORAGE).join("image.png");
    let original = fs::read(&asset)?;
    fs::remove_file(&asset)?;
    let error = workspace.export_bundle(&output).unwrap_err();
    assert!(error.to_string().contains("preflight found 2 issues"));
    assert!(!output.exists());
    fs::write(asset, original)?;
    workspace.export_bundle(&output)?;
    assert!(output.join(MANIFEST).is_file());
    Ok(())
}

#[test]
fn corrupted_asset_or_catalog_does_not_publish_and_can_be_retried() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let workspace = legacy(&fixture.path().join("legacy"))?;
    let bundle = fixture.path().join("bundle");
    let output = fixture.path().join("output");
    workspace.export_bundle(&bundle)?;

    let asset = fs::read_dir(bundle.join(STORAGE))?.next().unwrap()?.path();
    let bytes = fs::read(&asset)?;
    fs::write(&asset, b"changed")?;
    assert!(import_bundle(&bundle, &output)
        .unwrap_err()
        .to_string()
        .contains("asset checksum mismatch"));
    assert!(!output.exists());
    fs::write(asset, bytes)?;

    let catalog = bundle.join(DATABASE);
    let bytes = fs::read(&catalog)?;
    fs::write(&catalog, b"changed")?;
    assert!(import_bundle(&bundle, &output)
        .unwrap_err()
        .to_string()
        .contains("catalog checksum mismatch"));
    assert!(!output.exists());
    fs::write(catalog, bytes)?;

    import_bundle(&bundle, &output)?;
    assert!(output.join(DATABASE).is_file());
    let before = fs::read(output.join(DATABASE))?;
    assert!(import_bundle(&bundle, &output)
        .unwrap_err()
        .to_string()
        .contains("already exists"));
    assert!(workspace
        .export_bundle(&output)
        .unwrap_err()
        .to_string()
        .contains("already exists"));
    assert_eq!(fs::read(output.join(DATABASE))?, before);
    Ok(())
}

#[test]
fn rejects_unsupported_manifest_and_asset_list_mismatches() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let workspace = legacy(&fixture.path().join("legacy"))?;
    let bundle = fixture.path().join("bundle");
    let output = fixture.path().join("output");
    workspace.export_bundle(&bundle)?;
    let file = bundle.join(MANIFEST);
    let original = fs::read(&file)?;

    for (version, key, message) in [
        (99, None, "Unsupported workspace bundle version"),
        (VERSION, Some("../outside"), "Invalid asset digest"),
        (VERSION, Some(""), "missing from the workspace manifest"),
        (
            VERSION,
            Some("0000000000000000000000000000000000000000000000000000000000000000"),
            "unreferenced assets",
        ),
    ] {
        let mut manifest: Manifest = serde_json::from_slice(&original)?;
        manifest.version = version;
        match key {
            Some("") => manifest.assets.clear(),
            Some(key) => {
                manifest.assets.insert(key.into(), 42);
            }
            None => {}
        }
        fs::write(&file, serde_json::to_vec(&manifest)?)?;
        assert!(import_bundle(&bundle, &output)
            .unwrap_err()
            .to_string()
            .contains(message));
        assert!(!output.exists());
    }
    Ok(())
}

#[test]
fn failed_publication_reclaims_destination_without_touching_existing_paths() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let output = fixture.path().join("output");
    let stage = stage_for(&output)?;
    assert!(publish(stage.path(), &output, &[STORAGE, DATABASE]).is_err());
    assert!(stage.path().join(STORAGE).is_dir());
    assert!(!output.exists());

    fs::create_dir(&output)?;
    fs::write(output.join("user-file"), b"keep")?;
    assert!(publish(stage.path(), &output, &[STORAGE]).is_err());
    assert_eq!(fs::read(output.join("user-file"))?, b"keep");
    Ok(())
}

#[test]
fn failed_catalog_copy_rolls_back_schema_and_rows() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let workspace = legacy(&fixture.path().join("legacy"))?;
    let target = fixture.path().join("catalog.db");
    let mut asset_count = 0;
    let result = copy_catalog(&workspace.db, &target, |path| {
        asset_count += 1;
        if asset_count == 2 {
            return Err("test asset transfer failed".into());
        }
        Ok(path.to_owned())
    });
    assert!(result
        .unwrap_err()
        .to_string()
        .contains("test asset transfer failed"));

    let db = Connection::open(&target)?;
    let tables: u64 = db.query_row("SELECT count(*) FROM sqlite_schema", [], |row| row.get(0))?;
    assert_eq!(tables, 0);
    drop(db);
    copy_catalog(&workspace.db, &target, |path| Ok(path.to_owned()))?;
    let rows: u64 =
        Connection::open(target)?
            .query_row("SELECT count(*) FROM media_assets", [], |row| row.get(0))?;
    assert_eq!(rows, 2);
    Ok(())
}

#[test]
fn rejects_incompatible_catalog_version_and_noncanonical_paths() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let workspace = legacy(&fixture.path().join("legacy"))?;
    let bundle = fixture.path().join("bundle");
    let output = fixture.path().join("output");
    workspace.export_bundle(&bundle)?;
    let manifest_file = bundle.join(MANIFEST);
    let catalog = bundle.join(DATABASE);

    for (sql, message) in [
        (
            "PRAGMA user_version = 99",
            "Unsupported workspace catalog version",
        ),
        (
            "PRAGMA user_version = 3; UPDATE media_assets SET file_path = './' || file_path",
            "Non-portable asset path",
        ),
    ] {
        Connection::open(&catalog)?.execute_batch(sql)?;
        let mut manifest: Manifest = serde_json::from_slice(&fs::read(&manifest_file)?)?;
        manifest.catalog_sha256 = transfer(&catalog, io::sink())?.0;
        fs::write(&manifest_file, serde_json::to_vec(&manifest)?)?;
        assert!(import_bundle(&bundle, &output)
            .unwrap_err()
            .to_string()
            .contains(message));
        assert!(!output.exists());
    }
    Ok(())
}

#[test]
fn copy_and_digest_recovers_from_interrupted_reads() -> Result<()> {
    struct InterruptOnce(Option<&'static [u8]>);

    impl Read for InterruptOnce {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            match &mut self.0 {
                Some(bytes) => bytes.read(buffer),
                None => {
                    self.0 = Some(b"hello world");
                    Err(io::ErrorKind::Interrupted.into())
                }
            }
        }
    }

    let mut copy = Vec::new();
    let (digest, size) = copy_and_digest(InterruptOnce(None), &mut copy)?;
    assert_eq!(
        digest,
        "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"
    );
    assert_eq!(size, 11);
    assert_eq!(copy, b"hello world");
    Ok(())
}

#[cfg(unix)]
#[test]
fn refuses_external_storage_symlink() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let workspace = legacy(&fixture.path().join("legacy"))?;
    let bundle = fixture.path().join("bundle");
    let output = fixture.path().join("output");
    workspace.export_bundle(&bundle)?;
    let storage = fixture.path().join("outside");
    fs::rename(bundle.join(STORAGE), &storage)?;
    std::os::unix::fs::symlink(storage, bundle.join(STORAGE))?;
    assert!(import_bundle(&bundle, &output)
        .unwrap_err()
        .to_string()
        .contains("inside the bundle"));
    assert!(!output.exists());
    Ok(())
}

#[test]
fn only_installed_workspace_accepts_renames_and_preserves_annotation_class_ids() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let root = fixture.path().join("legacy");
    let bundle = fixture.path().join("bundle");
    let destination = fixture.path().join("rust");
    let legacy = legacy(&root)?;
    // Older portable catalogs have a schema version but no ownership identifier.
    Connection::open(root.join(DATABASE))?.pragma_update(None, "user_version", FIRST_VERSION)?;
    let original = fs::read(root.join(DATABASE))?;
    assert!(!legacy.can_edit_projects()?);
    assert!(legacy.rename_class("p", "c", "Vehicle").is_err());
    assert_eq!(fs::read(root.join(DATABASE))?, original);

    legacy.export_bundle(&bundle)?;
    let portable = Workspace::open(&bundle)?;
    assert!(!portable.can_edit_projects()?);
    import_bundle(&bundle, &destination)?;
    let workspace = Workspace::open(&destination)?;
    assert!(workspace.can_edit_projects()?);
    assert!(workspace
        .rename_class("other-project", "c", "Vehicle")
        .is_err());
    workspace.rename_class("p", "c", " Vehicle ")?;
    let class = &workspace.project_classes("p")?[0];
    assert_eq!(class.id, "c");
    assert_eq!(class.name, "Vehicle");
    let linked: String = workspace.db.query_row(
        "SELECT project_class_id FROM annotations WHERE id = 'label'",
        [],
        |row| row.get(0),
    )?;
    assert_eq!(linked, "c");
    assert_eq!(
        workspace.preview(&workspace.images("p")?[1])?.annotations[0].label,
        "Vehicle"
    );
    assert_eq!(fs::read(root.join(DATABASE))?, original);
    Ok(())
}

#[test]
fn imports_v1_bundles_and_round_trips_v2_label_mappings() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let root = fixture.path().join("legacy");
    let bundle = fixture.path().join("v1 bundle");
    let installed = fixture.path().join("installed");
    let legacy = legacy(&root)?;
    Connection::open(root.join(DATABASE))?.execute_batch(
        "INSERT INTO project_classes VALUES
            ('van', 'p', 'Van', '#abcdef'), ('spare', 'p', 'Spare', '#abcdef');",
    )?;
    legacy.export_bundle(&bundle)?;
    let catalog = bundle.join(DATABASE);
    let db = Connection::open(&catalog)?;
    db.execute_batch("DROP TABLE class_mappings; DROP TABLE cvat_sync_baselines; DROP TABLE cvat_sync_revisions; DROP TABLE cvat_sync_bindings;")?;
    db.pragma_update(None, "user_version", FIRST_VERSION)?;
    drop(db);
    let manifest_path = bundle.join(MANIFEST);
    let mut manifest: Manifest = serde_json::from_slice(&fs::read(&manifest_path)?)?;
    manifest.version = FIRST_VERSION;
    manifest.catalog_sha256 = transfer(&catalog, io::sink())?.0;
    fs::write(manifest_path, serde_json::to_vec(&manifest)?)?;
    import_bundle(&bundle, &installed)?;

    // Simulate an installed catalog created before the upgrade, with its ownership marker intact.
    let db = Connection::open(installed.join(DATABASE))?;
    db.execute_batch("DROP TABLE class_mappings; DROP TABLE cvat_sync_baselines; DROP TABLE cvat_sync_revisions; DROP TABLE cvat_sync_bindings;")?;
    db.pragma_update(None, "user_version", FIRST_VERSION)?;
    let workspace = Workspace::open(&installed)?;
    assert!(workspace.can_edit_projects()?);
    let source = workspace.plan_class_change("p", "c", Some("van"))?;
    assert_eq!(source.annotation_count(), 1);
    assert!(legacy.apply_class_change(&source).is_err());
    assert!(!has_class_mappings(&db)?);
    workspace.apply_class_change(&source)?;
    assert!(has_class_mappings(&db)?);
    let version: u32 = db.pragma_query_value(None, "user_version", |row| row.get(0))?;
    assert_eq!(version, 2);
    assert!(workspace.apply_class_change(&source).is_err());
    assert!(workspace.rename_class("p", "c", "Former car").is_err());
    workspace.apply_class_change(&workspace.plan_class_change("p", "spare", None)?)?;
    assert!(workspace.plan_class_change("p", "van", None).is_err());

    let new_bundle = fixture.path().join("v2 bundle");
    let restored = fixture.path().join("restored");
    workspace.export_bundle(&new_bundle)?;
    // A version 2 bundle has class mappings but no revision tables.
    let catalog = new_bundle.join(DATABASE);
    Connection::open(&catalog)?.execute_batch("DROP TABLE cvat_sync_baselines; DROP TABLE cvat_sync_revisions; DROP TABLE cvat_sync_bindings; PRAGMA user_version=2;")?;
    let mut manifest: Manifest = serde_json::from_slice(&fs::read(new_bundle.join(MANIFEST))?)?;
    manifest.version = 2;
    manifest.catalog_sha256 = transfer(&catalog, io::sink())?.0;
    fs::write(new_bundle.join(MANIFEST), serde_json::to_vec(&manifest)?)?;
    import_bundle(&new_bundle, &restored)?;
    let reopened = Workspace::open(&restored)?;
    let active = reopened.project_classes("p")?;
    assert_eq!(active.len(), 1);
    assert_eq!(active[0].id, "van");
    assert_eq!(
        reopened.preview(&reopened.images("p")?[1])?.annotations[0].label,
        "Van"
    );
    let annotation: (String, String, String) = reopened.db.query_row(
        "SELECT id, project_class_id, bbox FROM annotations",
        [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
    )?;
    assert_eq!(
        annotation,
        (
            "label".into(),
            "van".into(),
            r#"{"x":1,"y":2,"w":3,"h":4}"#.into()
        )
    );
    let original_name: String = reopened.db.query_row(
        "SELECT name FROM project_classes WHERE id = 'c'",
        [],
        |row| row.get(0),
    )?;
    assert_eq!(original_name, "Car");
    let mut query = reopened
        .db
        .prepare("SELECT id, target_id, annotation_count FROM class_mappings ORDER BY id")?;
    let mappings = query
        .query_map([], |row| {
            Ok((
                row.get::<_, String>(0)?,
                row.get::<_, Option<String>>(1)?,
                row.get::<_, u64>(2)?,
            ))
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    assert_eq!(
        mappings,
        [
            ("c".into(), Some("van".into()), 1),
            ("spare".into(), None, 0)
        ]
    );
    assert!(reopened.preflight()?.issues.is_empty());
    Ok(())
}

#[test]
fn class_mapping_checks_stale_plans_and_rolls_back_on_failure() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let workspace = legacy(&fixture.path().join("legacy"))?;
    let bundle = fixture.path().join("bundle");
    let installed = fixture.path().join("installed");
    Connection::open(workspace.root().join(DATABASE))?.execute_batch(
        "INSERT INTO projects VALUES ('other','u','Other','detection',NULL,'2024-01-01','2024-01-01');
         INSERT INTO project_classes VALUES
             ('van', 'p', 'Van', '#abcdef'), ('foreign', 'other', 'Foreign', '#abcdef');",
    )?;
    workspace.export_bundle(&bundle)?;
    import_bundle(&bundle, &installed)?;
    let workspace = Workspace::open(&installed)?;
    assert!(workspace.plan_class_change("p", "c", None).is_err());
    assert!(workspace.plan_class_change("p", "c", Some("c")).is_err());
    assert!(workspace
        .plan_class_change("p", "c", Some("foreign"))
        .is_err());
    assert!(workspace
        .plan_class_change("other", "foreign", None)
        .is_err());

    let plan = workspace.plan_class_change("p", "c", Some("van"))?;
    workspace.rename_class("p", "van", "Lorry")?;
    assert!(workspace
        .apply_class_change(&plan)
        .unwrap_err()
        .to_string()
        .contains("changed"));
    let db = Connection::open(installed.join(DATABASE))?;
    let plan = workspace.plan_class_change("p", "c", Some("van"))?;
    db.execute_batch(
        "INSERT INTO annotations SELECT 'extra', media_id, project_class_id, annotation_type, coordinates,
             bbox, area, is_model_generated, created_at, updated_at FROM annotations;
         CREATE TRIGGER reject_mapping BEFORE INSERT ON class_mappings
         BEGIN SELECT RAISE(ABORT, 'Injected mapping failure'); END;",
    )?;
    assert!(workspace
        .apply_class_change(&plan)
        .unwrap_err()
        .to_string()
        .contains("changed"));
    let plan = workspace.plan_class_change("p", "c", Some("van"))?;
    let error = workspace.apply_class_change(&plan).unwrap_err();
    assert!(error.to_string().contains("Injected mapping failure"));
    assert_eq!(workspace.project_classes("p")?.len(), 2);
    let unchanged: u64 = db.query_row(
        "SELECT count(*) FROM annotations WHERE project_class_id = 'c'",
        [],
        |row| row.get(0),
    )?;
    assert_eq!(unchanged, 2);
    Ok(())
}

#[test]
fn preflight_rejects_corrupt_replacement_chains() -> Result<()> {
    let fixture = tempfile::tempdir()?;
    let workspace = legacy(&fixture.path().join("legacy"))?;
    let bundle = fixture.path().join("bundle");
    let installed = fixture.path().join("installed");
    workspace.export_bundle(&bundle)?;
    import_bundle(&bundle, &installed)?;
    let db = Connection::open(installed.join(DATABASE))?;
    db.execute_batch(
        "INSERT INTO project_classes VALUES ('van','p','Van','#ffffff');
         INSERT INTO class_mappings VALUES ('c','van',1,'2026-01-01'), ('van','c',0,'2026-01-01');",
    )?;
    let workspace = Workspace::open(&installed)?;
    let report = workspace.preflight()?;
    assert!(report
        .issues
        .iter()
        .any(|issue| issue.id == "c" && issue.detail.contains("still has annotations")));
    assert!(report
        .issues
        .iter()
        .any(|issue| issue.id == "van" && issue.detail.contains("cycle")));
    let invalid_bundle = fixture.path().join("invalid");
    assert!(workspace.export_bundle(&invalid_bundle).is_err());
    assert!(!invalid_bundle.exists());
    Ok(())
}
