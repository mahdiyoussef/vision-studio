#![cfg(unix)]

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

use rusqlite::Connection;

struct Cluster {
    root: tempfile::TempDir,
    bin: PathBuf,
}

impl Cluster {
    fn start() -> Self {
        let bin = std::env::var_os("VISIONSTUDIO_TEST_PG_BIN")
            .map(PathBuf::from)
            .expect("Set VISIONSTUDIO_TEST_PG_BIN to the PostgreSQL binary directory.");
        let root = tempfile::Builder::new()
            .prefix("visionstudio-pg-test-")
            .tempdir_in("/tmp")
            .unwrap();
        let cluster = Self { root, bin };
        let mut init = Command::new(cluster.bin.join("initdb"));
        init.args([
            "--no-sync",
            "--auth=trust",
            "--locale=C",
            "--encoding=UTF8",
            "-U",
            "fixture",
        ])
        .arg("-D")
        .arg(cluster.data());
        if let Some(share) = std::env::var_os("VISIONSTUDIO_TEST_PG_SHARE") {
            init.arg("-L").arg(share);
        }
        success(init.output().unwrap());
        success(
            cluster
                .control()
                .arg("-l")
                .arg(cluster.root.path().join("server.log"))
                .arg("-o")
                .arg(format!("-h '' -k {}", cluster.root.path().display()))
                .arg("start")
                .output()
                .unwrap(),
        );
        cluster
    }

    fn data(&self) -> PathBuf {
        self.root.path().join("data")
    }

    fn control(&self) -> Command {
        let mut command = Command::new(self.bin.join("pg_ctl"));
        command
            .arg("-D")
            .arg(self.data())
            .arg("-w")
            .args(["-t", "10"]);
        command
    }

    fn psql(&self, user: &str) -> Command {
        let mut command = Command::new(self.bin.join("psql"));
        self.connect(&mut command, user);
        command.args(["-X", "-q", "-A", "-t", "-w", "-v", "ON_ERROR_STOP=1"]);
        command
    }

    fn query(&self, sql: &str) -> String {
        success(self.psql("fixture").arg("-c").arg(sql).output().unwrap())
    }

    fn app(&self, args: &[&Path]) -> Output {
        let mut command = Command::new(env!("CARGO_BIN_EXE_vision-studio-native"));
        self.connect(&mut command, "exporter");
        let path = std::env::join_paths(
            std::iter::once(self.bin.clone()).chain(
                std::env::var_os("PATH")
                    .iter()
                    .flat_map(std::env::split_paths),
            ),
        )
        .unwrap();
        command.env("PATH", path).args(args).output().unwrap()
    }

    fn connect(&self, command: &mut Command, user: &str) {
        for (name, _) in std::env::vars_os() {
            if name.to_string_lossy().starts_with("PG") {
                command.env_remove(name);
            }
        }
        command
            .env("PGHOST", self.root.path())
            .env("PGUSER", user)
            .env("PGDATABASE", "postgres");
    }
}

impl Drop for Cluster {
    fn drop(&mut self) {
        if self.data().join("postmaster.pid").exists() {
            let _ = self
                .control()
                .args(["-m", "fast", "stop"])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
        }
    }
}

fn success(output: Output) -> String {
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    String::from_utf8(output.stdout).unwrap()
}

#[test]
#[ignore = "requires PostgreSQL server tools and access to a local Unix socket"]
fn preflights_and_exports_a_live_postgres_catalog() {
    let cluster = Cluster::start();
    let fixture = tempfile::tempdir().unwrap();
    let source = fixture.path().join("legacy");
    let storage = source.join("storage");
    fs::create_dir_all(&storage).unwrap();
    let bytes = b"fixture bytes preserved exactly";
    fs::write(storage.join("picture.png"), bytes).unwrap();
    let bundle = fixture.path().join("bundle");
    let installed = fixture.path().join("installed");
    let preflight = Path::new("--preflight-postgres");
    let export = Path::new("--export-postgres");
    cluster.query(r#"
        CREATE TABLE users (id varchar PRIMARY KEY, email varchar, username varchar, created_at timestamp);
        CREATE TABLE projects (id varchar PRIMARY KEY, user_id varchar, name varchar, task_type varchar,
            description text, created_at timestamp, updated_at timestamp);
        CREATE TABLE project_classes (id varchar PRIMARY KEY, project_id varchar, name varchar, color varchar);
        CREATE TABLE media_assets (id varchar PRIMARY KEY, project_id varchar, filename varchar, file_path varchar,
            thumbnail_path varchar, mime_type varchar, width integer, height integer,
            annotation_status varchar, created_at timestamp);
        CREATE TABLE annotations (id varchar PRIMARY KEY, media_id varchar, project_class_id varchar,
            annotation_type varchar, coordinates json, bbox json, area double precision,
            is_model_generated boolean, created_at timestamp, updated_at timestamp);
        CREATE ROLE exporter LOGIN;
        GRANT SELECT ON ALL TABLES IN SCHEMA public TO exporter;
        INSERT INTO users VALUES ('u', 'user@example.test', 'owner', '2026-01-02');
        INSERT INTO projects VALUES ('p', 'u', 'Véhicules', 'detection', E'line 1\nline 2', '2026-01-02', '2026-01-03');
        INSERT INTO project_classes VALUES ('c', 'p', 'Car', '#abcdef');
        INSERT INTO media_assets VALUES
            ('a', 'p', 'picture.png', 'storage/picture.png', NULL, 'image/png', 100, NULL, 'completed', '2026-01-02'),
            ('b', 'missing-project', 'copy.png', '/unmapped/picture.png', NULL, 'image/png', NULL, 50, 'unannotated', '2026-01-02');
        INSERT INTO annotations VALUES ('label', 'a', 'c', 'box', '{"x":1.0000000000000000005,"y":2}',
            '{"x":1,"y":2,"w":3,"h":4}', 12, true, '2026-01-02', '2026-01-03');
    "#);
    let dirty = cluster.app(&[preflight, &source]);
    assert!(!dirty.status.success());
    let report = String::from_utf8(dirty.stdout).unwrap();
    assert!(
        report.contains("asset b — Project does not exist"),
        "{report}"
    );
    assert!(report.contains("legacy path needs remapping"), "{report}");
    assert!(!cluster.app(&[export, &source, &bundle]).status.success());
    assert!(!bundle.exists());

    cluster.query("UPDATE media_assets SET file_path = 'storage/picture.png', project_id = 'p' WHERE id = 'b'");
    let original = cluster.query("SELECT row_to_json(a) FROM annotations a");
    let report = success(cluster.app(&[preflight, &source]));
    assert!(
        report.contains("Projects: 1 | Classes: 1 | Assets: 2 | Annotations: 1"),
        "{report}"
    );
    assert!(report.contains("Issues: 0"), "{report}");

    cluster.query("ALTER TABLE annotations ENABLE ROW LEVEL SECURITY");
    let hidden = cluster.app(&[export, &source, &bundle]);
    assert!(!hidden.status.success());
    assert!(String::from_utf8_lossy(&hidden.stderr).contains("row-level security"));
    assert!(!bundle.exists());
    cluster.query("ALTER TABLE annotations DISABLE ROW LEVEL SECURITY");

    success(cluster.app(&[export, &source, &bundle]));
    assert_eq!(fs::read_dir(bundle.join("storage")).unwrap().count(), 1);
    assert!(!cluster.app(&[export, &source, &bundle]).status.success());
    assert_eq!(
        cluster.query("SELECT row_to_json(a) FROM annotations a"),
        original
    );

    success(cluster.app(&[Path::new("--import-workspace"), &bundle, &installed]));
    let db = Connection::open(installed.join("vision_studio.db")).unwrap();
    let project: (String, String) = db
        .query_row(
            "SELECT name, description FROM projects WHERE id = 'p'",
            [],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )
        .unwrap();
    assert_eq!(project, ("Véhicules".into(), "line 1\nline 2".into()));
    let annotation: (String, String, String, bool) = db.query_row(
        "SELECT media_id, project_class_id, coordinates, is_model_generated FROM annotations WHERE id = 'label'", [],
        |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?))
    ).unwrap();
    assert_eq!(
        annotation,
        (
            "a".into(),
            "c".into(),
            r#"{"x":1.0000000000000000005,"y":2}"#.into(),
            true
        )
    );
    let path: String = db
        .query_row(
            "SELECT file_path FROM media_assets WHERE id = 'a' AND width = 100 AND height IS NULL",
            [],
            |row| row.get(0),
        )
        .unwrap();
    assert_eq!(fs::read(installed.join(path)).unwrap(), bytes);
}
