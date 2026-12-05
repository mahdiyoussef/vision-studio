use std::fs;
use std::process::Command;

use rusqlite::Connection;

#[test]
fn migration_commands_publish_new_paths_and_refuse_replacement() -> vision_studio_engine::Result<()>
{
    let fixture = tempfile::tempdir()?;
    let legacy = fixture.path().join("legacy workspace");
    let bundle = fixture.path().join("migration bundle");
    let target = fixture.path().join("rust workspace");
    fs::create_dir(&legacy)?;
    let source = legacy.join("vision_studio.db");
    let db = Connection::open(&source)?;
    db.execute_batch(include_str!(
        "../../../crates/studio-engine/src/workspace_v1.sql"
    ))?;
    drop(db);
    let original = fs::read(&source)?;

    let binary = env!("CARGO_BIN_EXE_vision-studio-native");
    let export = Command::new(binary)
        .arg("--export-workspace")
        .args([&legacy, &bundle])
        .output()?;
    assert!(
        export.status.success(),
        "{}",
        String::from_utf8_lossy(&export.stderr)
    );

    let import = || {
        Command::new(binary)
            .arg("--import-workspace")
            .args([&bundle, &target])
            .output()
    };
    let result = import()?;
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    assert!(target.join("vision_studio.db").is_file());

    let repeated = import()?;
    assert!(!repeated.status.success());
    assert!(String::from_utf8_lossy(&repeated.stderr).contains("Destination already exists"));
    assert_eq!(fs::read(source)?, original);
    Ok(())
}

#[test]
fn initializes_an_empty_workspace_without_replacing_existing_paths() {
    let fixture = tempfile::tempdir().unwrap();
    let root = fixture.path().join("empty workspace");
    let app = env!("CARGO_BIN_EXE_vision-studio-native");
    let invoke = |flag| {
        std::process::Command::new(app)
            .arg(flag)
            .arg(&root)
            .output()
            .unwrap()
    };
    assert!(invoke("--new-workspace").status.success());
    let catalog = root.join("vision_studio.db");
    let original = std::fs::read(&catalog).unwrap();
    let check = invoke("--check");
    assert!(check.status.success());
    assert!(String::from_utf8_lossy(&check.stdout).contains("Projects: 0 | Images: 0"));
    assert!(!invoke("--new-workspace").status.success());
    assert_eq!(std::fs::read(catalog).unwrap(), original);
    assert!(!std::process::Command::new(app)
        .arg("--new-workspace")
        .output()
        .unwrap()
        .status
        .success());
}

#[test]
fn media_scan_cli_reports_individual_results_as_json() {
    let fixture = tempfile::tempdir().unwrap();
    std::fs::write(fixture.path().join("corrupt.webp"), b"not a webp").unwrap();
    std::fs::write(fixture.path().join("notes.txt"), b"notes").unwrap();
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_vision-studio-native"))
        .arg("--scan-media-folder")
        .arg(fixture.path())
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let report: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(report["entries"][0]["relative_path"], "corrupt.webp");
    assert_eq!(report["entries"][0]["outcome"], "error");
    assert_eq!(report["entries"][1]["outcome"], "skipped");
    assert_eq!(std::fs::read_dir(fixture.path()).unwrap().count(), 2);
}

#[test]
fn import_media_cli_reports_failures_for_each_file() -> vision_studio_engine::Result<()> {
    use vision_studio_engine::{create_workspace, ProjectTemplate, Workspace};
    let fixture = tempfile::tempdir()?;
    let source = fixture.path().join("source");
    let root = fixture.path().join("workspace");
    std::fs::create_dir(&source)?;
    std::fs::write(source.join("bad.png"), b"invalid image")?;
    create_workspace(&root)?;
    let workspace = Workspace::open(&root)?;
    let project = workspace.create_project("Images", ProjectTemplate::Detection, &["Item"])?;
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_vision-studio-native"))
        .arg("--import-media")
        .arg(&root)
        .arg(&project)
        .arg(&source)
        .output()?;
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let report: serde_json::Value = serde_json::from_slice(&output.stdout)?;
    assert_eq!(report["entries"][0]["relative_path"], "bad.png");
    assert_eq!(report["entries"][0]["outcome"], "error");
    assert!(workspace.images(&project)?.is_empty());
    Ok(())
}
