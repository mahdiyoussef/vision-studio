use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::path::Path;

use rusqlite::{params_from_iter, types::Value, Connection, OpenFlags};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use super::{Result, Workspace};

pub(crate) const VERSION: u32 = 3;
pub(crate) const FIRST_VERSION: u32 = 1;
// SQLite's application identifier for installed Rust catalogs (ASCII VSTD).
pub(crate) const APPLICATION_ID: u32 = 0x5653_5444;
pub(crate) const DATABASE: &str = "vision_studio.db";
const MANIFEST: &str = "manifest.json";
const STORAGE: &str = "storage";

mod postgres;
pub use postgres::{export_postgres, preflight_postgres};

const TABLES: &[(&str, &str)] = &[
    ("users", "id,email,username,created_at"),
    ("projects", "id,user_id,name,task_type,description,created_at,updated_at"),
    ("project_classes", "id,project_id,name,color"),
    (
        "media_assets",
        "id,project_id,filename,file_path,mime_type,width,height,annotation_status,created_at",
    ),
    (
        "annotations",
        "id,media_id,project_class_id,annotation_type,coordinates,bbox,area,is_model_generated,created_at,updated_at",
    ),
];

const SCHEMA: &str = include_str!("workspace_v1.sql");
const CLASS_MAPPINGS_SCHEMA: &str = include_str!("workspace_v2.sql");
const SYNC_SCHEMA: &str = include_str!("workspace_v3.sql");
const SYNC_TABLES: &[(&str, &str)] = &[
    (
        "cvat_sync_bindings",
        "id,project_id,server,task_id,mapping,revision",
    ),
    (
        "cvat_sync_revisions",
        "id,binding_id,ordinal,source_sha256,source_json,review_json,created_at",
    ),
    ("cvat_sync_baselines", "id,binding_id,media_id,annotations"),
];

pub(crate) fn has_sync(db: &Connection) -> rusqlite::Result<bool> {
    db.query_row(
        "SELECT count(*) = 3 FROM sqlite_schema WHERE type = 'table'
         AND name IN ('cvat_sync_bindings','cvat_sync_revisions','cvat_sync_baselines')",
        [],
        |row| row.get(0),
    )
}

pub(crate) fn upgrade_to_sync(db: &Connection) -> Result<()> {
    if !has_class_mappings(db)? {
        upgrade_to_class_mappings(db)?;
    }
    if !has_sync(db)? {
        db.execute_batch(SYNC_SCHEMA)?;
    }
    db.pragma_update(None, "user_version", VERSION)?;
    Ok(())
}

pub(crate) fn has_class_mappings(db: &Connection) -> rusqlite::Result<bool> {
    db.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name = 'class_mappings' AND type = 'table')",
        [],
        |row| row.get(0),
    )
}

pub(crate) fn upgrade_to_class_mappings(db: &Connection) -> Result<()> {
    db.execute_batch(CLASS_MAPPINGS_SCHEMA)?;
    db.pragma_update(None, "user_version", 2)?;
    Ok(())
}

#[derive(Deserialize, Serialize)]
struct Manifest {
    version: u32,
    catalog_sha256: String,
    assets: BTreeMap<String, u64>,
}

impl Workspace {
    /// Creates a portable bundle in a new directory without writing to the source workspace.
    pub fn export_bundle(&self, destination: &Path) -> Result<()> {
        let stage = stage_for(destination)?;
        self.export_to_stage(destination, &stage)
    }

    fn export_to_stage(&self, destination: &Path, stage: &tempfile::TempDir) -> Result<()> {
        let snapshot = self.db.unchecked_transaction()?;
        require_clean(self, &snapshot)?;

        let mut assets = BTreeMap::new();
        let storage = stage.path().join(STORAGE);
        let database = stage.path().join(DATABASE);
        copy_catalog(&snapshot, &database, |path| {
            let source = self.asset_path(Path::new(path))?;
            let mut copy = tempfile::NamedTempFile::new_in(&storage)?;
            let (digest, length) = transfer(&source, copy.as_file_mut())?;
            if !assets.contains_key(&digest) {
                copy.persist_noclobber(storage.join(&digest))?;
                assets.insert(digest.clone(), length);
            }
            Ok(format!("{STORAGE}/{digest}"))
        })?;
        snapshot.commit()?;

        let (catalog_sha256, _) = transfer(&database, io::sink())?;
        let manifest = Manifest {
            version: VERSION,
            catalog_sha256,
            assets,
        };
        let manifest_file = File::create(stage.path().join(MANIFEST))?;
        let mut writer = BufWriter::new(manifest_file);
        serde_json::to_writer_pretty(&mut writer, &manifest)?;
        writer.flush()?;

        publish(stage.path(), destination, &[STORAGE, MANIFEST, DATABASE])
    }
}

/// Publishes an empty Rust workspace without replacing an existing path.
pub fn create_workspace(destination: &Path) -> Result<()> {
    let stage = stage_for(destination)?;
    let mut db = Connection::open(stage.path().join(DATABASE))?;
    let transaction = db.transaction()?;
    initialize_catalog(&transaction)?;
    transaction.pragma_update(None, "application_id", APPLICATION_ID)?;
    transaction.commit()?;
    drop(db);
    publish(stage.path(), destination, &[STORAGE, DATABASE])
}

/// Verifies a bundle and creates a separate Rust workspace in a new directory.
pub fn import_bundle(bundle: &Path, destination: &Path) -> Result<()> {
    let bundle = bundle.canonicalize()?;
    let manifest: Manifest =
        serde_json::from_reader(BufReader::new(open_regular(&bundle.join(MANIFEST))?))?;
    if !(FIRST_VERSION..=VERSION).contains(&manifest.version) {
        return Err(format!("Unsupported workspace bundle version {}", manifest.version).into());
    }
    if !manifest.assets.keys().all(|digest| {
        digest.len() == 64
            && digest
                .bytes()
                .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    }) {
        return Err("Invalid asset digest in workspace bundle".into());
    }
    if !fs::symlink_metadata(bundle.join(STORAGE))?.is_dir() {
        return Err("Bundle storage must be a directory inside the bundle".into());
    }

    let stage = stage_for(destination)?;
    let verified_catalog = tempfile::NamedTempFile::new_in(stage.path())?;
    let (digest, _) = copy_and_digest(
        open_regular(&bundle.join(DATABASE))?,
        verified_catalog.as_file(),
    )?;
    if digest != manifest.catalog_sha256 {
        return Err("Workspace bundle catalog checksum mismatch".into());
    }
    let db =
        Connection::open_with_flags(verified_catalog.path(), OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    db.pragma_update(None, "trusted_schema", false)?;
    let source = Workspace { root: bundle, db };
    let version: u32 = source
        .db
        .pragma_query_value(None, "user_version", |row| row.get(0))?;
    if version != manifest.version {
        return Err(format!("Unsupported workspace catalog version {version}").into());
    }
    if has_class_mappings(&source.db)? != (version >= 2) || has_sync(&source.db)? != (version >= 3)
    {
        return Err("Workspace catalog schema does not match its bundle version.".into());
    }
    require_clean(&source, &source.db)?;

    let storage = stage.path().join(STORAGE);
    let mut copied = BTreeMap::new();
    copy_catalog(&source.db, &stage.path().join(DATABASE), |path| {
        let digest = path
            .strip_prefix("storage/")
            .ok_or_else(|| format!("Non-portable asset path in workspace bundle: {path}"))?;
        let expected_size = manifest
            .assets
            .get(digest)
            .ok_or_else(|| format!("Asset {digest} is missing from the workspace manifest"))?;
        if !copied.contains_key(digest) {
            let input = source.asset_path(Path::new(path))?;
            let (actual, length) = transfer(&input, File::create_new(storage.join(digest))?)?;
            if actual != digest || length != *expected_size {
                return Err(format!("Workspace bundle asset checksum mismatch: {digest}").into());
            }
            copied.insert(digest.to_owned(), length);
        }
        Ok(path.to_owned())
    })?;
    if copied != manifest.assets {
        return Err("Workspace manifest contains unreferenced assets".into());
    }

    let db = Connection::open(stage.path().join(DATABASE))?;
    db.pragma_update(None, "application_id", APPLICATION_ID)?;
    drop(db);
    publish(stage.path(), destination, &[STORAGE, DATABASE])
}

fn require_clean(workspace: &Workspace, db: &Connection) -> Result<()> {
    let report = workspace.preflight_snapshot(db)?;
    if let Some(issue) = report.issues.first() {
        return Err(format!(
            "Workspace preflight found {} issues. First issue: {} {} — {}",
            report.issues.len(),
            issue.entity,
            issue.id,
            issue.detail
        )
        .into());
    }
    Ok(())
}

fn copy_catalog(
    source: &Connection,
    destination: &Path,
    mut map_asset: impl FnMut(&str) -> Result<String>,
) -> Result<()> {
    let source_version: u32 = source.pragma_query_value(None, "user_version", |row| row.get(0))?;
    let application_id: u32 =
        source.pragma_query_value(None, "application_id", |row| row.get(0))?;
    if application_id == APPLICATION_ID && !(FIRST_VERSION..=VERSION).contains(&source_version) {
        return Err("This Rust catalog version is unsupported. Use the application version that created it.".into());
    }
    if source_version >= 3 && !has_sync(source)? {
        return Err(
            "The revisioned catalog is missing CVAT sync tables. Repair it before exporting."
                .into(),
        );
    }
    let mut db = Connection::open(destination)?;
    db.pragma_update(None, "foreign_keys", true)?;
    let transaction = db.transaction()?;
    initialize_catalog(&transaction)?;
    let mapping_table = ("class_mappings", "id,target_id,annotation_count,created_at");
    let mappings = has_class_mappings(source)?.then_some(&mapping_table);
    let sync_tables = if has_sync(source)? { SYNC_TABLES } else { &[] };
    for (table, columns) in TABLES.iter().chain(mappings).chain(sync_tables) {
        let mut read = source.prepare(&format!("SELECT {columns} FROM {table} ORDER BY id"))?;
        let count = read.column_count();
        let placeholders = vec!["?"; count].join(",");
        let mut insert = transaction.prepare(&format!(
            "INSERT INTO {table} ({columns}) VALUES ({placeholders})"
        ))?;
        let mut rows = read.query([])?;
        while let Some(row) = rows.next()? {
            let mut values = (0..count)
                .map(|index| row.get::<_, Value>(index))
                .collect::<rusqlite::Result<Vec<_>>>()?;
            if *table == "media_assets" {
                let path: String = row.get("file_path")?;
                let index = row.as_ref().column_index("file_path")?;
                values[index] = Value::Text(map_asset(&path)?);
            }
            insert.execute(params_from_iter(values))?;
        }
    }
    transaction.commit()?;
    Ok(())
}

fn initialize_catalog(db: &Connection) -> Result<()> {
    db.execute_batch(SCHEMA)?;
    upgrade_to_sync(db)
}

fn stage_for(destination: &Path) -> Result<tempfile::TempDir> {
    match fs::symlink_metadata(destination) {
        Ok(_) => {
            return Err(format!("Destination already exists: {}", destination.display()).into())
        }
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => return Err(error.into()),
    }
    let parent = destination
        .parent()
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let stage = tempfile::Builder::new()
        .prefix(".visionstudio-migration-")
        .tempdir_in(parent)?;
    fs::create_dir(stage.path().join(STORAGE))?;
    Ok(stage)
}

/// Reserve the name exclusively and publish the database last, which makes the workspace openable.
fn publish(stage: &Path, destination: &Path, entries: &[&str]) -> Result<()> {
    fs::create_dir(destination)?;
    let mut published = Vec::new();
    for entry in entries {
        if let Err(error) = fs::rename(stage.join(entry), destination.join(entry)) {
            for previous in published.into_iter().rev() {
                let _ = fs::rename(destination.join(previous), stage.join(previous));
            }
            let _ = fs::remove_dir(destination);
            return Err(error.into());
        }
        published.push(entry);
    }
    Ok(())
}

fn open_regular(path: &Path) -> Result<File> {
    if !fs::symlink_metadata(path)?.is_file() {
        return Err(format!("Bundle entry must be a regular file: {}", path.display()).into());
    }
    Ok(File::open(path)?)
}

fn transfer(path: &Path, output: impl Write) -> Result<(String, u64)> {
    copy_and_digest(File::open(path)?, output)
}

pub(crate) fn copy_and_digest(
    mut input: impl Read,
    mut output: impl Write,
) -> Result<(String, u64)> {
    let mut hash = Sha256::new();
    let mut size = 0;
    let mut bytes = [0; 64 * 1024];
    loop {
        let count = match input.read(&mut bytes) {
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            result => result?,
        };
        if count == 0 {
            break;
        }
        output.write_all(&bytes[..count])?;
        hash.update(&bytes[..count]);
        size += count as u64;
    }
    output.flush()?;
    Ok((format!("{:x}", hash.finalize()), size))
}

#[cfg(test)]
mod tests;
