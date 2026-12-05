use std::ffi::OsString;
use std::io::Read;
use std::path::PathBuf;

use serde::de::DeserializeOwned;
use vision_studio_engine::{
    cvat::{CvatSnapshot, CvatSyncPlan},
    Result, Workspace,
};

pub fn run(flag: &str, mut args: impl Iterator<Item = OsString>) -> Result<()> {
    let (root, argument) = match (args.next(), args.next(), args.next()) {
        (Some(root), Some(argument), None) => (PathBuf::from(root), argument),
        _ => return Err("Provide a Rust workspace and a snapshot/review JSON file, or a revision ID for export.".into()),
    };
    let workspace = Workspace::open(&root)?;
    let output = match flag {
        "--review-cvat-sync" => {
            let snapshot: CvatSnapshot = read_json(PathBuf::from(argument), 8 * 1024 * 1024)?;
            serde_json::to_value(workspace.review_cvat_sync(&snapshot)?)?
        }
        "--apply-cvat-sync" => {
            let plan: CvatSyncPlan = read_json(PathBuf::from(argument), 64 * 1024 * 1024)?;
            serde_json::to_value(workspace.apply_cvat_sync(&plan)?)?
        }
        "--export-cvat-revision" => {
            let id = argument.to_str().ok_or("The revision ID must be UTF-8.")?;
            serde_json::to_value(workspace.cvat_sync_revision(id)?)?
        }
        _ => return Err("Unknown CVAT sync command.".into()),
    };
    serde_json::to_writer_pretty(std::io::stdout().lock(), &output)?;
    println!();
    Ok(())
}

fn read_json<T: DeserializeOwned>(path: PathBuf, limit: u64) -> Result<T> {
    let file = std::fs::File::open(path)?;
    if !file.metadata()?.is_file() {
        return Err("Choose a regular JSON file for CVAT sync.".into());
    }
    let mut bytes = Vec::new();
    file.take(limit + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > limit {
        return Err("The CVAT sync JSON file exceeds the size limit.".into());
    }
    Ok(serde_json::from_slice(&bytes)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limits_json_size_and_rejects_incomplete_input() -> Result<()> {
        let temporary = tempfile::NamedTempFile::new()?;
        std::fs::write(temporary.path(), b"{\"value\":1}")?;
        assert_eq!(
            read_json::<serde_json::Value>(temporary.path().into(), 32)?["value"],
            1
        );
        assert!(read_json::<serde_json::Value>(temporary.path().into(), 2).is_err());
        std::fs::write(temporary.path(), b"{")?;
        assert!(read_json::<serde_json::Value>(temporary.path().into(), 32).is_err());
        assert!(run("--review-cvat-sync", [].into_iter()).is_err());
        Ok(())
    }
}
