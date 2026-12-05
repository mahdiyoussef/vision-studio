use std::time::Duration;

use reqwest::blocking::{Client, Response};
use reqwest::Url;
use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::{Result, Workspace};

const JOB_JOURNAL: &str = "
    CREATE TABLE IF NOT EXISTS python_training_jobs (
        api_base_url TEXT NOT NULL,
        job_id TEXT NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        status TEXT NOT NULL,
        event_cursor INTEGER NOT NULL DEFAULT 0 CHECK (event_cursor >= 0),
        checkpoint_path TEXT,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (api_base_url, job_id)
    )";

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PythonJobReference {
    pub api_base_url: String,
    pub job_id: String,
    pub project_id: String,
    pub name: String,
    pub status: String,
    pub event_cursor: u64,
    pub checkpoint_path: Option<String>,
}

impl Workspace {
    pub fn save_python_job(
        &self,
        api_base_url: &str,
        job: &PythonTrainingJob,
        event_cursor: u64,
    ) -> Result<()> {
        validate_id(&job.id)?;
        validate_id(&job.project_id)?;
        let event_cursor = i64::try_from(event_cursor)?;
        let mut db = self.project_writer()?;
        ensure_job_journal(&db)?;
        db.execute(
            "INSERT INTO python_training_jobs
                 (api_base_url, job_id, project_id, name, status, event_cursor, checkpoint_path)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)
             ON CONFLICT(api_base_url, job_id) DO UPDATE SET
                 project_id = excluded.project_id, name = excluded.name, status = excluded.status,
                 event_cursor = max(python_training_jobs.event_cursor, excluded.event_cursor),
                 checkpoint_path = excluded.checkpoint_path, updated_at = CURRENT_TIMESTAMP",
            params![
                api_base_url,
                job.id,
                job.project_id,
                job.name,
                job.status,
                event_cursor,
                job.checkpoint_path,
            ],
        )?;
        Ok(())
    }

    pub fn update_python_job(
        &self,
        api_base_url: &str,
        job: &PythonTrainingJob,
        event_cursor: u64,
    ) -> Result<()> {
        let event_cursor = i64::try_from(event_cursor)?;
        let mut db = self.project_writer()?;
        ensure_job_journal(&db)?;
        let changed = db.execute(
            "UPDATE python_training_jobs SET status = ?1, event_cursor = max(event_cursor, ?2),
                 checkpoint_path = ?3, updated_at = CURRENT_TIMESTAMP
             WHERE api_base_url = ?4 AND job_id = ?5 AND project_id = ?6",
            params![
                job.status,
                event_cursor,
                job.checkpoint_path,
                api_base_url,
                job.id,
                job.project_id,
            ],
        )?;
        if changed != 1 {
            return Err("The Python job reference is not saved in this workspace.".into());
        }
        Ok(())
    }

    pub fn reset_python_job_cursor(
        &self,
        api_base_url: &str,
        job_id: &str,
        project_id: &str,
        event_cursor: u64,
    ) -> Result<()> {
        let event_cursor = i64::try_from(event_cursor)?;
        let db = self.project_writer()?;
        ensure_job_journal(&db)?;
        let changed = db.execute(
            "UPDATE python_training_jobs SET event_cursor = ?1, updated_at = CURRENT_TIMESTAMP
             WHERE api_base_url = ?2 AND job_id = ?3 AND project_id = ?4",
            params![event_cursor, api_base_url, job_id, project_id],
        )?;
        if changed != 1 {
            return Err("The Python job reference is not saved in this workspace.".into());
        }
        Ok(())
    }

    pub fn python_job_references(&self, project_id: &str) -> Result<Vec<PythonJobReference>> {
        validate_id(project_id)?;
        let db = self.project_writer()?;
        ensure_job_journal(&db)?;
        let mut statement = db.prepare(
            "SELECT api_base_url, job_id, project_id, name, status, event_cursor, checkpoint_path
             FROM python_training_jobs WHERE project_id = ?1
             ORDER BY updated_at DESC, job_id",
        )?;
        let rows = statement.query_map([project_id], |row| {
            Ok(PythonJobReference {
                api_base_url: row.get(0)?,
                job_id: row.get(1)?,
                project_id: row.get(2)?,
                name: row.get(3)?,
                status: row.get(4)?,
                event_cursor: u64::try_from(row.get::<_, i64>(5)?).map_err(|error| {
                    rusqlite::Error::FromSqlConversionFailure(
                        5,
                        rusqlite::types::Type::Integer,
                        Box::new(error),
                    )
                })?,
                checkpoint_path: row.get(6)?,
            })
        })?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }
}

fn ensure_job_journal(db: &Connection) -> Result<()> {
    db.execute_batch(JOB_JOURNAL)?;
    Ok(())
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
pub struct PythonTrainingJob {
    pub id: String,
    pub project_id: String,
    pub name: String,
    pub status: String,
    pub execution_mode: String,
    pub attempt: u32,
    pub dataset_version_id: Option<String>,
    pub checkpoint_path: Option<String>,
    pub error_message: Option<String>,
    #[serde(default)]
    pub metrics_history: Vec<Value>,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
pub struct TrainingJobRequest {
    pub name: String,
    pub model_variant: String,
    pub config_yaml: String,
    pub demo_mode: bool,
    pub dataset_version_id: Option<String>,
}

#[derive(Clone, Debug, Deserialize, PartialEq)]
pub struct TrainingJobEventBatch {
    pub protocol_version: u8,
    pub snapshot: Value,
    pub events: Vec<Value>,
    pub next_cursor: u64,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
pub struct TrainingJobCancelResponse {
    pub id: String,
    pub status: String,
    pub message: String,
}

#[derive(Deserialize)]
struct JobEnvelope {
    protocol_version: u8,
    job: PythonTrainingJob,
}

#[derive(Deserialize)]
struct JobListEnvelope {
    protocol_version: u8,
    jobs: Vec<PythonTrainingJob>,
}

#[derive(Deserialize)]
struct EventBatchEnvelope {
    protocol_version: u8,
    snapshot: Value,
    events: Vec<Value>,
    next_cursor: u64,
}

pub struct PythonJobClient {
    base_url: Url,
    client: Client,
}

impl PythonJobClient {
    pub fn new(base_url: &str) -> Result<Self> {
        let mut base_url = Url::parse(base_url)?;
        if !matches!(base_url.scheme(), "http" | "https")
            || base_url.host_str().is_none()
            || !base_url.username().is_empty()
            || base_url.password().is_some()
            || base_url.query().is_some()
            || base_url.fragment().is_some()
        {
            return Err("Enter an HTTP(S) API URL without credentials, query, or fragment.".into());
        }
        if !base_url.path().ends_with('/') {
            let path = format!("{}/", base_url.path());
            base_url.set_path(&path);
        }
        let client = Client::builder()
            .connect_timeout(Duration::from_secs(3))
            .timeout(Duration::from_secs(10))
            .redirect(reqwest::redirect::Policy::none())
            .build()?;
        Ok(Self { base_url, client })
    }

    pub fn submit(
        &self,
        project_id: &str,
        request: &TrainingJobRequest,
    ) -> Result<PythonTrainingJob> {
        validate_id(project_id)?;
        let response = self
            .client
            .post(self.endpoint(&format!(
                "v1/projects/{project_id}/training-jobs"
            ))?)
            .json(request)
            .send()?;
        let envelope: JobEnvelope = decode(response)?;
        ensure_protocol(envelope.protocol_version)?;
        validate_job(&envelope.job, project_id)?;
        Ok(envelope.job)
    }

    pub fn list(&self, project_id: &str) -> Result<Vec<PythonTrainingJob>> {
        validate_id(project_id)?;
        let response = self
            .client
            .get(self.endpoint(&format!(
                "v1/projects/{project_id}/training-jobs"
            ))?)
            .send()?;
        let envelope: JobListEnvelope = decode(response)?;
        ensure_protocol(envelope.protocol_version)?;
        for job in &envelope.jobs {
            validate_job(job, project_id)?;
        }
        Ok(envelope.jobs)
    }

    pub fn get(&self, job_id: &str) -> Result<PythonTrainingJob> {
        validate_id(job_id)?;
        let response = self
            .client
            .get(self.endpoint(&format!("v1/training-jobs/{job_id}"))?)
            .send()?;
        let envelope: JobEnvelope = decode(response)?;
        ensure_protocol(envelope.protocol_version)?;
        validate_job_id(&envelope.job, job_id)?;
        Ok(envelope.job)
    }

    pub fn cancel(&self, job_id: &str) -> Result<TrainingJobCancelResponse> {
        validate_id(job_id)?;
        let response = self
            .client
            .post(self.endpoint(&format!(
                "v1/training-jobs/{job_id}/cancel"
            ))?)
            .send()?;
        let response = ensure_success(response)?;
        let envelope: CancelEnvelope = response.json()?;
        ensure_protocol(envelope.protocol_version)?;
        validate_id(&envelope.job.id)?;
        if envelope.job.id != job_id {
            return Err("The Python API returned a different job than requested.".into());
        }
        Ok(envelope.job)
    }

    pub fn events_after(&self, job_id: &str, cursor: u64) -> Result<TrainingJobEventBatch> {
        validate_id(job_id)?;
        let mut endpoint = self.endpoint(&format!("v1/training-jobs/{job_id}/events"))?;
        endpoint
            .query_pairs_mut()
            .append_pair("after", &cursor.to_string());
        let response = self.client.get(endpoint).send()?;
        let envelope: EventBatchEnvelope = decode(response)?;
        ensure_protocol(envelope.protocol_version)?;
        Ok(TrainingJobEventBatch {
            protocol_version: envelope.protocol_version,
            snapshot: envelope.snapshot,
            events: envelope.events,
            next_cursor: envelope.next_cursor,
        })
    }

    fn endpoint(&self, path: &str) -> Result<Url> {
        Ok(self.base_url.join(path)?)
    }
}

#[derive(Deserialize)]
struct CancelEnvelope {
    protocol_version: u8,
    job: TrainingJobCancelResponse,
}

fn validate_id(value: &str) -> Result<()> {
    if value.is_empty()
        || !value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_'))
    {
        return Err("The API returned an invalid job or project ID.".into());
    }
    Ok(())
}

fn validate_job(job: &PythonTrainingJob, expected_project_id: &str) -> Result<()> {
    validate_id(&job.id)?;
    validate_id(&job.project_id)?;
    if job.project_id != expected_project_id {
        return Err("The Python API returned a job for a different project.".into());
    }
    Ok(())
}

fn validate_job_id(job: &PythonTrainingJob, expected_job_id: &str) -> Result<()> {
    validate_id(&job.id)?;
    validate_id(&job.project_id)?;
    if job.id != expected_job_id {
        return Err("The Python API returned a different job than requested.".into());
    }
    Ok(())
}

fn ensure_protocol(version: u8) -> Result<()> {
    if version != 1 {
        return Err(format!("Unsupported Python job protocol version {version}.").into());
    }
    Ok(())
}

fn decode<T: for<'de> Deserialize<'de>>(response: Response) -> Result<T> {
    ensure_success(response)?.json().map_err(Into::into)
}

fn ensure_success(response: Response) -> Result<Response> {
    let status = response.status();
    if status.is_success() {
        return Ok(response);
    }
    let detail = response
        .text()
        .unwrap_or_else(|_| "The server did not provide an error detail.".into());
    let detail = detail.chars().take(400).collect::<String>();
    Err(format!("Python API returned HTTP {status}: {detail}").into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{create_workspace, ProjectTemplate, Workspace};
    use std::io::{BufRead, BufReader, Write};
    use std::net::TcpListener;
    use std::thread;

    fn job(project_id: &str) -> PythonTrainingJob {
        PythonTrainingJob {
            id: "job-1".into(),
            project_id: project_id.into(),
            name: "Baseline".into(),
            status: "running".into(),
            execution_mode: "real".into(),
            attempt: 2,
            dataset_version_id: Some("dataset-1".into()),
            checkpoint_path: Some("runs/best.pt".into()),
            error_message: None,
            metrics_history: vec![serde_json::json!({"epoch": 1, "map50": 0.7})],
        }
    }

    #[test]
    fn validates_api_origins_and_identifiers() {
        assert!(PythonJobClient::new("file:///tmp/api").is_err());
        assert!(PythonJobClient::new("http://user:password@localhost:8000").is_err());
        assert!(PythonJobClient::new("http://localhost:8000?token=secret").is_err());
        assert!(validate_id("../job").is_err());
        assert!(validate_id("job-1_2").is_ok());
        assert!(PythonJobClient::new("http://127.0.0.1:8000/api").is_ok());
    }

    #[test]
    fn job_reference_and_event_cursor_survive_workspace_reopen() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        create_workspace(&root)?;
        let project_id = {
            let workspace = Workspace::open(&root)?;
            workspace.create_project("Training", ProjectTemplate::Detection, &["Object"])?
        };
        let api = "http://127.0.0.1:8000/";
        {
            let workspace = Workspace::open(&root)?;
            workspace.save_python_job(api, &job(&project_id), 3)?;
            workspace.update_python_job(api, &job(&project_id), 5)?;
            workspace.reset_python_job_cursor(api, "job-1", &project_id, 2)?;
        }
        let reopened = Workspace::open(&root)?;
        let references = reopened.python_job_references(&project_id)?;
        assert_eq!(references.len(), 1);
        assert_eq!(references[0], PythonJobReference {
            api_base_url: api.into(),
            job_id: "job-1".into(),
            project_id,
            name: "Baseline".into(),
            status: "running".into(),
            event_cursor: 2,
            checkpoint_path: Some("runs/best.pt".into()),
        });
        Ok(())
    }

    #[test]
    fn client_uses_versioned_api_and_rejects_jobs_for_other_projects() -> Result<()> {
        let listener = TcpListener::bind("127.0.0.1:0")?;
        let address = listener.local_addr()?;
        let worker = thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            let mut reader = BufReader::new(stream.try_clone().unwrap());
            let mut request_line = String::new();
            reader.read_line(&mut request_line).unwrap();
            assert_eq!(
                request_line.trim_end(),
                "GET /api/v1/projects/project-1/training-jobs HTTP/1.1",
            );
            loop {
                let mut line = String::new();
                reader.read_line(&mut line).unwrap();
                if line == "\r\n" || line.is_empty() {
                    break;
                }
            }
            let body = r#"{"protocol_version":1,"jobs":[{
                "id":"job-1","project_id":"different-project","name":"Run","status":"queued",
                "execution_mode":"real","attempt":0,"dataset_version_id":null,
                "checkpoint_path":null,"error_message":null,"metrics_history":[]
            }]}"#;
            write!(
                stream,
                "HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{}",
                body.len(),
                body,
            )
            .unwrap();
        });
        let client = PythonJobClient::new(&format!("http://{address}/api"))?;
        let error = client.list("project-1").unwrap_err().to_string();
        assert!(error.contains("different project"));
        worker.join().unwrap();
        Ok(())
    }
}
