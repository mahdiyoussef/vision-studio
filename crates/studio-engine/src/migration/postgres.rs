use std::fmt::Write as _;
use std::io::{self, BufRead, BufReader, Seek};
use std::process::{Command, Stdio};

use super::{initialize_catalog, stage_for, Connection, Path, Result, Workspace, TABLES};
use crate::PreflightReport;
use rusqlite::{params_from_iter, types::Value};

/// Checks the legacy PostgreSQL catalog and the files under the local workspace root.
pub fn preflight_postgres(root: &Path) -> Result<PreflightReport> {
    let temporary = tempfile::tempdir()?;
    read_workspace(root, temporary.path())?.preflight()
}

/// Exports a PostgreSQL snapshot and its local media into the standard workspace bundle.
pub fn export_postgres(root: &Path, destination: &Path) -> Result<()> {
    let stage = stage_for(destination)?;
    let workspace = read_workspace(root, stage.path())?;
    workspace.export_to_stage(destination, &stage)
}

fn read_workspace(root: &Path, temporary: &Path) -> Result<Workspace> {
    let root = root.canonicalize()?;
    if !["PGSERVICE", "PGDATABASE"]
        .iter()
        .any(|name| std::env::var_os(name).is_some_and(|value| !value.is_empty()))
    {
        return Err("Set PGSERVICE or PGDATABASE to select the legacy PostgreSQL catalog.".into());
    }

    // Spool to private temporary storage so a large catalog never needs to fit in memory.
    let mut output = tempfile::tempfile_in(temporary)?;
    let mut psql = Command::new("psql");
    psql.args(["-X", "-q", "-A", "-t", "-w", "-v", "ON_ERROR_STOP=1"])
        .env("PGCLIENTENCODING", "UTF8")
        .stdin(Stdio::null())
        .stdout(output.try_clone()?);
    for query in snapshot_queries() {
        psql.arg("-c").arg(query);
    }
    let status = psql.status().map_err(|error| {
        if error.kind() == io::ErrorKind::NotFound {
            "Install the PostgreSQL client (psql) and make it available on PATH.".to_owned()
        } else {
            format!("Could not launch psql: {error}")
        }
    })?;
    if !status.success() {
        return Err(
            format!("PostgreSQL snapshot failed ({status}). See the psql error above.").into(),
        );
    }
    output.rewind()?;
    let catalog = temporary.join("postgres-snapshot.db");
    let mut db = Connection::open(&catalog)?;
    read_snapshot(&mut db, BufReader::new(output))?;
    drop(db);
    let db = Connection::open_with_flags(catalog, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    Ok(Workspace { root, db })
}

fn snapshot_queries() -> Vec<String> {
    let mut queries = vec![
        "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY".into(),
        "SET LOCAL search_path TO pg_catalog;
         SET LOCAL extra_float_digits TO 3;
         SET LOCAL DateStyle TO 'ISO, YMD';
         SET LOCAL TimeZone TO 'UTC';
         SET LOCAL row_security TO off"
            .into(),
    ];
    for (table, columns) in TABLES {
        queries.push(format!("SELECT '{table}'"));
        let mut query = String::from("SELECT json_build_array(");
        for (index, column) in columns.split(',').enumerate() {
            if index > 0 {
                query.push(',');
            }
            // Keep timestamps, arbitrary-precision geometry JSON and PostgreSQL's float text.
            write!(query, "{column}::text").expect("writing to a String");
        }
        write!(query, ") FROM public.{table} ORDER BY id").expect("writing to a String");
        queries.push(query);
    }
    queries.push("COMMIT".into());
    queries.push("SELECT 'complete'".into());
    queries
}

fn read_snapshot(db: &mut Connection, reader: impl BufRead) -> Result<()> {
    // Allow broken references in this temporary copy so preflight can report their IDs.
    db.pragma_update(None, "foreign_keys", false)?;
    let tx = db.transaction()?;
    initialize_catalog(&tx)?;
    let mut lines = reader.lines().peekable();
    for (index, (table, fields)) in TABLES.iter().enumerate() {
        if lines.next().transpose()?.as_deref() != Some(*table) {
            return Err(format!("PostgreSQL snapshot is missing the {table} section.").into());
        }
        let columns: Vec<_> = fields.split(',').collect();
        let placeholders = vec!["?"; columns.len()].join(",");
        let mut insert = tx.prepare(&format!(
            "INSERT INTO {table} ({fields}) VALUES ({placeholders})"
        ))?;
        let next = TABLES.get(index + 1).map_or("complete", |(table, _)| table);
        while let Some(line) = lines.next_if(|line| line.as_ref().is_ok_and(|line| line != next)) {
            let row: Vec<Option<String>> = serde_json::from_str(&line?)
                .map_err(|error| format!("Invalid PostgreSQL row in {table}: {error}"))?;
            if row.len() != columns.len() {
                return Err(format!("Unexpected column count in PostgreSQL {table} row.").into());
            }
            let values = columns
                .iter()
                .zip(row)
                .map(|(column, value)| sqlite_value(column, value))
                .collect::<Result<Vec<_>>>()?;
            insert.execute(params_from_iter(values))?;
        }
    }
    if lines.next().transpose()?.as_deref() != Some("complete")
        || lines.next().transpose()?.is_some()
    {
        return Err("PostgreSQL snapshot did not end at the expected record.".into());
    }
    tx.commit()?;
    Ok(())
}

fn sqlite_value(column: &str, value: Option<String>) -> Result<Value> {
    let Some(value) = value else {
        return Ok(Value::Null);
    };
    match column {
        "width" | "height" => Ok(Value::Integer(value.parse()?)),
        "area" => {
            let area: f64 = value.parse()?;
            if !area.is_finite() {
                return Err("A PostgreSQL annotation has a non-finite area.".into());
            }
            Ok(Value::Real(area))
        }
        "is_model_generated" => Ok(Value::Integer(i64::from(value.parse::<bool>()?))),
        _ => Ok(Value::Text(value)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SNAPSHOT: &str = concat!(
        "users\n",
        "[\"u\",\"x@example.test\",\"x\",\"2026-01-01 00:00:00\"]\n",
        "projects\n",
        "[\"p\",\"u\",\"Piñata\",\"detection\",\"line 1\\nline 2\",\"2026-01-01 00:00:00\",\"2026-01-01 00:00:00\"]\n",
        "project_classes\n",
        "[\"c\",\"p\",\"Car\",\"#ffffff\"]\n",
        "media_assets\n",
        "[\"m\",\"missing-project\",\"a.png\",\"storage/a.png\",\"image/png\",\"100\",null,\"unannotated\",\"2026-01-01 00:00:00\"]\n",
        "annotations\n",
        "[\"a\",\"m\",\"c\",\"box\",\"{\\\"x\\\":1.0000000000000000005,\\\"y\\\":2}\",\"{}\",\"3.14\",\"true\",\"2026-01-01 00:00:00\",\"2026-01-01 00:00:00\"]\n",
        "complete\n",
    );

    #[test]
    fn snapshot_preserves_unicode_json_and_nullable_values_for_preflight() -> Result<()> {
        let mut db = Connection::open_in_memory()?;
        read_snapshot(&mut db, SNAPSHOT.as_bytes())?;
        let description: String =
            db.query_row("SELECT description FROM projects", [], |row| row.get(0))?;
        assert_eq!(description, "line 1\nline 2");
        let dimensions: (String, i64, Option<i64>) = db.query_row(
            "SELECT project_id, width, height FROM media_assets",
            [],
            |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
        )?;
        assert_eq!(dimensions, ("missing-project".into(), 100, None));
        let annotation: (String, f64, bool) = db.query_row(
            "SELECT coordinates, area, is_model_generated FROM annotations",
            [],
            |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
        )?;
        assert_eq!(annotation.0, r#"{"x":1.0000000000000000005,"y":2}"#);
        assert_eq!(annotation.1.to_string(), "3.14");
        assert!(annotation.2);
        Ok(())
    }

    #[test]
    fn incomplete_or_invalid_snapshot_rolls_back_the_temporary_catalog() -> Result<()> {
        for snapshot in [
            SNAPSHOT.trim_end_matches("complete\n").to_owned(),
            SNAPSHOT.replace("project_classes\n", ""),
            SNAPSHOT.replace("\"3.14\"", "\"NaN\""),
            SNAPSHOT.replace(",\"true\"", ""),
            SNAPSHOT.replace("\"100\"", "100"),
            format!("{SNAPSHOT}extra\n"),
        ] {
            let mut db = Connection::open_in_memory()?;
            assert!(read_snapshot(&mut db, snapshot.as_bytes()).is_err());
            let tables: u32 =
                db.query_row("SELECT count(*) FROM sqlite_schema", [], |row| row.get(0))?;
            assert_eq!(tables, 0);
        }
        Ok(())
    }
}
