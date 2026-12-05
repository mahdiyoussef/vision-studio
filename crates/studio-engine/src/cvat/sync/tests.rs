use super::*;
use crate::{create_workspace, import_bundle, prepare_media_import, ProjectTemplate};

fn fixture() -> Result<(tempfile::TempDir, Workspace, CvatSnapshot)> {
    let temporary = tempfile::tempdir()?;
    let root = temporary.path().join("workspace");
    let source = temporary.path().join("source");
    std::fs::create_dir(&source)?;
    image::RgbImage::new(100, 80).save(source.join("image.png"))?;
    create_workspace(&root)?;
    let workspace = Workspace::open(&root)?;
    let project = workspace.create_project("Images", ProjectTemplate::Segmentation, &["Object"])?;
    workspace.import_media(&project, &prepare_media_import(&source, || false)?, || {
        false
    })?;
    let media = &workspace.images(&project)?[0];
    let snapshot = CvatSnapshot {
        format_version: 1,
        server: "http://localhost:8080".into(),
        task_id: 5,
        labels: BTreeMap::from([(11, workspace.project_classes(&project)?[0].id.clone())]),
        project_id: project,
        frames: vec![CvatFrameMapping {
            frame: 0,
            media_id: media.id.clone(),
            sha256: hash(&std::fs::read(source.join("image.png"))?),
            width: 100,
            height: 80,
        }],
        annotations: json!({"version":1,"tags":[],"tracks":[],"shapes":[
            {"id":17,"frame":0,"label_id":11,"type":"rectangle","points":[1.25,2.75,30.5,40.125],"source":"manual"},
            {"id":18,"frame":0,"label_id":11,"type":"polygon","points":[10.1,12.2,50.3,12.2,40.4,60.5],"source":"auto"}
        ], "extra_metadata":{"preserve":"verbatim values"}}),
    };
    Ok((temporary, workspace, snapshot))
}

fn counts(workspace: &Workspace) -> Result<(u64, u64)> {
    Ok(workspace.db.query_row(
        "SELECT (SELECT count(*) FROM annotations),(SELECT count(*) FROM cvat_sync_revisions)",
        [],
        |row| Ok((row.get(0)?, row.get(1)?)),
    )?)
}

#[test]
fn reviews_without_writes_and_repeated_imports_keep_ids_and_exact_source() -> Result<()> {
    let (_temporary, workspace, snapshot) = fixture()?;
    let original = std::fs::read(workspace.root.join("vision_studio.db"))?;
    let plan = workspace.review_cvat_sync(&snapshot)?;
    assert_eq!(plan.frames[0].decision, SyncDecision::Import);
    assert_eq!(
        std::fs::read(workspace.root.join("vision_studio.db"))?,
        original
    );
    let first = workspace.apply_cvat_sync(&plan)?;
    assert_eq!(first.changed_frames, 1);
    assert_eq!(counts(&workspace)?, (2, 1));
    assert_eq!(
        workspace
            .cvat_sync_revision(&first.revision_id)?
            .annotations,
        snapshot.annotations
    );
    assert!(workspace.cvat_sync_revision("missing").is_err());
    let next = workspace.review_cvat_sync(&snapshot)?;
    assert_eq!(next.frames[0].decision, SyncDecision::Unchanged);
    let repeated = workspace.apply_cvat_sync(&next)?;
    assert!(repeated.already_imported);
    assert_eq!(first.revision_id, repeated.revision_id);
    let raw: String =
        workspace
            .db
            .query_row("SELECT source_json FROM cvat_sync_revisions", [], |row| {
                row.get(0)
            })?;
    let saved: CvatSnapshot = serde_json::from_str(&raw)?;
    assert_eq!(saved.annotations, snapshot.annotations);
    assert_eq!(counts(&workspace)?, (2, 1));
    let preview = workspace.preview(&workspace.images(&snapshot.project_id)?[0])?;
    assert_eq!(preview.annotations.len(), 2);
    assert!(preview
        .annotations
        .iter()
        .any(|annotation| annotation.model_generated));
    Ok(())
}

#[test]
fn concurrent_edits_require_a_resolution_and_keeping_local_retains_the_common_baseline(
) -> Result<()> {
    let (_temporary, workspace, mut snapshot) = fixture()?;
    workspace.apply_cvat_sync(&workspace.review_cvat_sync(&snapshot)?)?;
    let db = workspace.project_writer()?;
    db.execute(
        "UPDATE annotations SET bbox=json_set(bbox,'$.x',5) WHERE annotation_type='box'",
        [],
    )?;
    snapshot.annotations["version"] = json!(2);
    snapshot.annotations["shapes"][0]["points"][0] = json!(8);
    let mut plan = workspace.review_cvat_sync(&snapshot)?;
    let frame = &plan.frames[0];
    assert_eq!(frame.decision, SyncDecision::Conflict);
    assert_ne!(frame.local, frame.baseline);
    assert_ne!(frame.incoming, frame.baseline);
    assert!(workspace
        .apply_cvat_sync(&plan)
        .unwrap_err()
        .to_string()
        .contains("Resolve the conflict"));
    plan.frames[0].resolution = Some(SyncResolution::Local);
    assert_eq!(workspace.apply_cvat_sync(&plan)?.changed_frames, 0);
    let mut retry = workspace.review_cvat_sync(&snapshot)?;
    assert_eq!(retry.frames[0].decision, SyncDecision::Conflict);
    assert_eq!(retry.frames[0].baseline, plan.frames[0].baseline);
    retry.frames[0].resolution = Some(SyncResolution::Remote);
    assert_eq!(workspace.apply_cvat_sync(&retry)?.changed_frames, 1);
    assert_eq!(
        workspace.review_cvat_sync(&snapshot)?.frames[0].decision,
        SyncDecision::Unchanged
    );
    Ok(())
}

#[test]
fn preserves_local_only_edits_and_imports_remote_deletions_after_review() -> Result<()> {
    let (_temporary, workspace, mut snapshot) = fixture()?;
    workspace.apply_cvat_sync(&workspace.review_cvat_sync(&snapshot)?)?;
    workspace
        .project_writer()?
        .execute("DELETE FROM annotations WHERE annotation_type='box'", [])?;
    let plan = workspace.review_cvat_sync(&snapshot)?;
    assert_eq!(plan.frames[0].decision, SyncDecision::KeepLocal);
    assert!(workspace.apply_cvat_sync(&plan)?.already_imported);
    assert_eq!(counts(&workspace)?.0, 1);
    // Restore the common baseline before testing a remote deletion.
    let mut remote = snapshot.clone();
    remote.annotations["shapes"]
        .as_array_mut()
        .unwrap()
        .remove(0);
    let reconciled = workspace.review_cvat_sync(&remote)?;
    assert_eq!(reconciled.frames[0].decision, SyncDecision::Unchanged);
    workspace.apply_cvat_sync(&reconciled)?;
    snapshot.annotations["shapes"] = json!([]);
    let deletion = workspace.review_cvat_sync(&snapshot)?;
    assert_eq!(deletion.frames[0].decision, SyncDecision::Import);
    workspace.apply_cvat_sync(&deletion)?;
    assert_eq!(counts(&workspace)?.0, 0);
    Ok(())
}

#[test]
fn rejects_stale_plans_and_modified_review_contents() -> Result<()> {
    let (_temporary, workspace, snapshot) = fixture()?;
    let original = workspace.review_cvat_sync(&snapshot)?;
    let mut edited = original.clone();
    edited.frames[0].incoming[0].points[0] += 1.0;
    assert!(workspace
        .apply_cvat_sync(&edited)
        .unwrap_err()
        .to_string()
        .contains("changed"));
    let mut encoded = serde_json::to_value(&original)?;
    encoded["snapshot"]["annotations"]["version"] = json!(999);
    let tampered: CvatSyncPlan = serde_json::from_value(encoded)?;
    assert!(workspace.apply_cvat_sync(&tampered).is_err());
    workspace.apply_cvat_sync(&original)?;
    assert!(workspace
        .apply_cvat_sync(&original)
        .unwrap_err()
        .to_string()
        .contains("changed"));
    assert_eq!(counts(&workspace)?, (2, 1));
    Ok(())
}

#[test]
fn archives_unsupported_payloads_without_partially_replacing_their_frames() -> Result<()> {
    let (_temporary, workspace, mut snapshot) = fixture()?;
    snapshot.annotations["shapes"][0]["rotation"] = json!(45);
    let plan = workspace.review_cvat_sync(&snapshot)?;
    assert_eq!(plan.frames[0].decision, SyncDecision::Unsupported);
    assert_eq!(plan.unsupported[0].path, "/shapes/0");
    let result = workspace.apply_cvat_sync(&plan)?;
    assert_eq!(result.blocked_frames, 1);
    assert_eq!(counts(&workspace)?, (0, 1));
    let raw: String =
        workspace
            .db
            .query_row("SELECT source_json FROM cvat_sync_revisions", [], |row| {
                row.get(0)
            })?;
    assert_eq!(
        serde_json::from_str::<CvatSnapshot>(&raw)?.annotations,
        snapshot.annotations
    );
    snapshot.annotations["tracks"] = json!([{ "id": 90, "shapes": [] }]);
    assert!(workspace
        .review_cvat_sync(&snapshot)?
        .unsupported
        .iter()
        .any(|warning| warning.path == "/tracks"));
    Ok(())
}

#[test]
fn validates_payloads_labels_bounds_frame_identity_and_image_hashes() -> Result<()> {
    let (_temporary, workspace, snapshot) = fixture()?;
    let mut cases = Vec::new();
    let mut bad = snapshot.clone();
    bad.annotations.as_object_mut().unwrap().remove("tracks");
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.annotations["shapes"][0]["points"][2] = json!(101);
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.annotations["shapes"][1]["id"] = json!(17);
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.annotations["shapes"][0]["frame"] = json!(4);
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.annotations["shapes"][0]["label_id"] = json!(999);
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.frames[0].sha256 = "0".repeat(64);
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.frames[0].width = 99;
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.frames.push(bad.frames[0].clone());
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.labels.insert(12, bad.labels[&11].clone());
    cases.push(bad);
    let mut bad = snapshot.clone();
    bad.annotations["shapes"][1]["points"] = json!([-0.0, 0, 0, 0, 10, 0, 10, 10]);
    cases.push(bad);
    for bad in cases {
        assert!(
            workspace.review_cvat_sync(&bad).is_err(),
            "Accepted {bad:?}"
        );
    }
    let plan = workspace.review_cvat_sync(&snapshot)?;
    let media = &workspace.images(&snapshot.project_id)?[0];
    std::fs::write(workspace.asset_path(&media.file_path)?, b"changed bytes")?;
    assert!(workspace
        .apply_cvat_sync(&plan)
        .unwrap_err()
        .to_string()
        .contains("checksum"));
    assert_eq!(counts(&workspace)?, (0, 0));
    Ok(())
}

#[test]
fn rolls_back_annotation_changes_history_and_schema_upgrade_together() -> Result<()> {
    let (_temporary, workspace, snapshot) = fixture()?;
    let db = workspace.project_writer()?;
    db.execute_batch("DROP TABLE cvat_sync_baselines; DROP TABLE cvat_sync_revisions; DROP TABLE cvat_sync_bindings;
        PRAGMA user_version=2;
        CREATE TRIGGER fail_sync BEFORE INSERT ON annotations WHEN new.annotation_type='polygon'
        BEGIN SELECT RAISE(ABORT,'Injected failure'); END;")?;
    assert!(workspace.can_edit_projects()?);
    let plan = workspace.review_cvat_sync(&snapshot)?;
    assert!(workspace
        .apply_cvat_sync(&plan)
        .unwrap_err()
        .to_string()
        .contains("Injected failure"));
    assert!(!has_sync(&db)?);
    assert_eq!(
        db.query_row::<u64, _, _>("SELECT count(*) FROM annotations", [], |row| row.get(0))?,
        0
    );
    assert_eq!(
        db.pragma_query_value::<u32, _>(None, "user_version", |row| row.get(0))?,
        2
    );
    db.execute_batch("DROP TRIGGER fail_sync")?;
    workspace.apply_cvat_sync(&plan)?;
    assert!(workspace.can_edit_projects()?);
    assert!(has_sync(&db)?);
    Ok(())
}

#[test]
fn preserves_revisions_baselines_and_subpixel_geometry_through_bundle_round_trip() -> Result<()> {
    let (temporary, workspace, snapshot) = fixture()?;
    let first = workspace.apply_cvat_sync(&workspace.review_cvat_sync(&snapshot)?)?;
    let bundle = temporary.path().join("bundle");
    let target = temporary.path().join("restored");
    workspace.export_bundle(&bundle)?;
    import_bundle(&bundle, &target)?;
    let restored = Workspace::open(&target)?;
    let plan = restored.review_cvat_sync(&snapshot)?;
    assert_eq!(plan.frames[0].decision, SyncDecision::Unchanged);
    for (actual, expected) in plan.frames[0].local.iter().zip(&plan.frames[0].incoming) {
        assert_eq!(actual.id, expected.id);
        for (x, y) in actual.points.iter().zip(&expected.points) {
            assert!((x - y).abs() <= 0.000_001);
        }
    }
    assert_eq!(
        restored.apply_cvat_sync(&plan)?.revision_id,
        first.revision_id
    );
    assert_eq!(counts(&restored)?, (2, 1));
    assert!(restored.preflight()?.issues.is_empty());
    Ok(())
}

#[test]
fn concurrent_reviewed_imports_have_a_single_winner() -> Result<()> {
    let (_temporary, workspace, snapshot) = fixture()?;
    let plan = workspace.review_cvat_sync(&snapshot)?;
    let barrier = std::sync::Arc::new(std::sync::Barrier::new(2));
    let workers: Vec<_> = (0..2)
        .map(|_| {
            let root = workspace.root.clone();
            let plan = plan.clone();
            let barrier = barrier.clone();
            std::thread::spawn(move || {
                let workspace = Workspace::open(&root).unwrap();
                barrier.wait();
                workspace.apply_cvat_sync(&plan)
            })
        })
        .collect();
    let outcomes: Vec<_> = workers
        .into_iter()
        .map(|worker| worker.join().unwrap())
        .collect();
    assert_eq!(outcomes.iter().filter(|result| result.is_ok()).count(), 1);
    assert_eq!(counts(&workspace)?, (2, 1));
    Ok(())
}

#[test]
fn rejects_mapping_drift_older_sources_and_corrupted_revision_content() -> Result<()> {
    let (_temporary, workspace, mut snapshot) = fixture()?;
    snapshot.annotations["version"] = json!(3);
    let result = workspace.apply_cvat_sync(&workspace.review_cvat_sync(&snapshot)?)?;
    let mut older = snapshot.clone();
    older.annotations["version"] = json!(2);
    assert!(workspace
        .review_cvat_sync(&older)
        .unwrap_err()
        .to_string()
        .contains("older"));
    let mut remapped = snapshot.clone();
    remapped.frames[0].frame = 1;
    assert!(workspace
        .review_cvat_sync(&remapped)
        .unwrap_err()
        .to_string()
        .contains("different media or class mapping"));
    workspace.project_writer()?.execute(
        "UPDATE cvat_sync_revisions SET source_json='{}' WHERE id=?1",
        [&result.revision_id],
    )?;
    assert!(workspace
        .cvat_sync_revision(&result.revision_id)
        .unwrap_err()
        .to_string()
        .contains("checksum"));
    Ok(())
}

#[test]
fn refuses_exports_that_would_drop_unknown_or_incomplete_revision_schemas() -> Result<()> {
    let (temporary, workspace, snapshot) = fixture()?;
    workspace.apply_cvat_sync(&workspace.review_cvat_sync(&snapshot)?)?;
    let db = workspace.project_writer()?;
    db.pragma_update(None, "user_version", 99)?;
    assert!(!workspace.can_edit_projects()?);
    let bundle = temporary.path().join("bundle");
    assert!(workspace
        .export_bundle(&bundle)
        .unwrap_err()
        .to_string()
        .contains("unsupported"));
    assert!(!bundle.exists());
    db.pragma_update(None, "user_version", 3)?;
    db.execute_batch("DROP TABLE cvat_sync_baselines")?;
    assert!(workspace
        .export_bundle(&bundle)
        .unwrap_err()
        .to_string()
        .contains("missing CVAT sync tables"));
    assert!(!bundle.exists());
    Ok(())
}
