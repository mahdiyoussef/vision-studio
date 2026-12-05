use std::fs;
use std::process::Command;

use rusqlite::Connection;
use serde_json::{json, Value};
use vision_studio_engine::{
    create_workspace, prepare_media_import, ProjectTemplate, Result, Workspace,
};

#[test]
fn keyboard_cli_reviews_applies_reimports_and_exports_revision_sources() -> Result<()> {
    let temporary = tempfile::tempdir()?;
    let root = temporary.path().join("workspace");
    let source = temporary.path().join("source");
    fs::create_dir(&source)?;
    // Valid one-pixel PNG. The import path decodes it using the same pipeline as user media.
    let png: &[u8] = &[
        137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 1, 0, 0, 0, 1, 8, 4,
        0, 0, 0, 181, 28, 12, 2, 0, 0, 0, 11, 73, 68, 65, 84, 120, 218, 99, 100, 248, 15, 0, 1, 5,
        1, 1, 39, 24, 227, 102, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96, 130,
    ];
    fs::write(source.join("sample.png"), png)?;
    create_workspace(&root)?;
    let workspace = Workspace::open(&root)?;
    let project =
        workspace.create_project("CLI images", ProjectTemplate::Detection, &["Object"])?;
    let media_plan = prepare_media_import(&source, || false)?;
    let digest = serde_json::to_value(media_plan.scan())?["entries"][0]["sha256"].clone();
    let report = workspace.import_media(&project, &media_plan, || false)?;
    assert_eq!(
        workspace.images(&project)?.len(),
        1,
        "{}",
        serde_json::to_string(&report)?
    );
    let media_id = &workspace.images(&project)?[0].id;
    let class_id = &workspace.project_classes(&project)?[0].id;
    let mut snapshot = json!({
        "format_version":1,"server":"http://localhost:8080","task_id":5,"project_id":project,
        "frames":[{"frame":0,"media_id":media_id,"sha256":digest,"width":1,"height":1}],
        "labels":{"11":class_id},
        "annotations":{"version":1,"tags":[],"tracks":[],"shapes":[
            {"id":17,"type":"rectangle","frame":0,"label_id":11,"points":[0,0,1,1]}
        ]}
    });
    let input = temporary.path().join("snapshot.json");
    let review = temporary.path().join("review.json");
    fs::write(&input, serde_json::to_vec(&snapshot)?)?;
    let app = env!("CARGO_BIN_EXE_vision-studio-native");
    let invoke = |flag: &str, argument: &std::ffi::OsStr| {
        Command::new(app)
            .arg(flag)
            .arg(&root)
            .arg(argument)
            .output()
    };
    let original = fs::read(root.join("vision_studio.db"))?;
    let plan = invoke("--review-cvat-sync", input.as_os_str())?;
    assert!(
        plan.status.success(),
        "{}",
        String::from_utf8_lossy(&plan.stderr)
    );
    assert_eq!(fs::read(root.join("vision_studio.db"))?, original);
    fs::write(&review, &plan.stdout)?;
    let applied = invoke("--apply-cvat-sync", review.as_os_str())?;
    assert!(
        applied.status.success(),
        "{}",
        String::from_utf8_lossy(&applied.stderr)
    );
    let result: Value = serde_json::from_slice(&applied.stdout)?;
    assert_eq!(result["changed_frames"], 1);
    assert!(!invoke("--apply-cvat-sync", review.as_os_str())?
        .status
        .success());
    let repeated = invoke("--review-cvat-sync", input.as_os_str())?;
    fs::write(&review, repeated.stdout)?;
    let repeated = invoke("--apply-cvat-sync", review.as_os_str())?;
    assert!(repeated.status.success());
    assert_eq!(
        serde_json::from_slice::<Value>(&repeated.stdout)?["already_imported"],
        true
    );
    let id = result["revision_id"].as_str().unwrap();
    let archived = invoke("--export-cvat-revision", std::ffi::OsStr::new(id))?;
    assert!(archived.status.success());
    assert_eq!(
        serde_json::from_slice::<Value>(&archived.stdout)?["annotations"],
        snapshot["annotations"]
    );
    let db = Connection::open(root.join("vision_studio.db"))?;
    db.execute("UPDATE annotations SET bbox=json_set(bbox,'$.w',0.5)", [])?;
    snapshot["annotations"]["version"] = json!(2);
    snapshot["annotations"]["shapes"][0]["points"][2] = json!(0.75);
    fs::write(&input, serde_json::to_vec(&snapshot)?)?;
    let conflict = invoke("--review-cvat-sync", input.as_os_str())?;
    assert!(
        conflict.status.success(),
        "{}",
        String::from_utf8_lossy(&conflict.stderr)
    );
    let mut conflict: Value = serde_json::from_slice(&conflict.stdout)?;
    assert_eq!(conflict["frames"][0]["decision"], "conflict");
    fs::write(&review, serde_json::to_vec(&conflict)?)?;
    assert!(!invoke("--apply-cvat-sync", review.as_os_str())?
        .status
        .success());
    conflict["frames"][0]["resolution"] = json!("remote");
    fs::write(&review, serde_json::to_vec(&conflict)?)?;
    let resolved = invoke("--apply-cvat-sync", review.as_os_str())?;
    assert!(
        resolved.status.success(),
        "{}",
        String::from_utf8_lossy(&resolved.stderr)
    );
    assert_eq!(
        serde_json::from_slice::<Value>(&resolved.stdout)?["changed_frames"],
        1
    );
    assert_eq!(
        db.query_row::<u64, _, _>("SELECT count(*) FROM annotations", [], |row| row.get(0))?,
        1
    );
    Ok(())
}
