use std::fs::File;
use std::io::Read;
use std::time::Duration;

use reqwest::blocking::multipart::{Form, Part};
use reqwest::{StatusCode, Url};
use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use super::{CvatClient, CvatConnection, HttpFailure};
use crate::{Media, Result, Workspace};

const MAX_IMAGES: usize = 100;
const MAX_BYTES: u64 = 32 * 1024 * 1024;
const JOURNAL: &str = "
    CREATE TABLE IF NOT EXISTS cvat_uploads (
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        server TEXT NOT NULL,
        account_id INTEGER NOT NULL,
        revision INTEGER NOT NULL DEFAULT 0,
        plan TEXT NOT NULL,
        stage TEXT NOT NULL,
        PRIMARY KEY (project_id, server, account_id)
    )";

#[derive(Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct CvatUploadPlan {
    project_id: String,
    project_name: String,
    labels: Vec<Label>,
    images: Vec<Image>,
}

#[derive(Debug, Serialize, Deserialize, PartialEq, Eq)]
struct Label {
    name: String,
    #[serde(rename = "type")]
    kind: String,
}

#[derive(Debug, Serialize, Deserialize, PartialEq, Eq)]
struct Image {
    id: String,
    filename: String,
    mime: String,
    digest: String,
    bytes: u64,
}

#[derive(Debug, PartialEq, Eq)]
pub struct CvatUploadProgress {
    pub task_id: u64,
    pub request_id: String,
    pub status: String,
}

impl CvatUploadPlan {
    pub fn project_name(&self) -> &str {
        &self.project_name
    }
    pub fn image_count(&self) -> usize {
        self.images.len()
    }
    pub fn byte_count(&self) -> u64 {
        self.images.iter().map(|image| image.bytes).sum()
    }
    pub fn labels(&self) -> impl Iterator<Item = &str> {
        self.labels.iter().map(|label| label.name.as_str())
    }
}

impl Workspace {
    /// Reviews the files and labels that will be sent, without contacting CVAT.
    pub fn plan_cvat_upload(&self, project_id: &str) -> Result<CvatUploadPlan> {
        if !self.can_edit_projects()? {
            return Err("Open a Rust workspace to upload images to CVAT.".into());
        }
        let snapshot = self.db.unchecked_transaction()?;
        let project = self
            .projects()?
            .into_iter()
            .find(|project| project.id == project_id)
            .ok_or("The selected project no longer exists.")?;
        let kind = match project.task_type.as_str() {
            "detection" => "rectangle",
            "segmentation" => "polygon",
            "classification" => "tag",
            _ => return Err("This project type cannot be uploaded to CVAT.".into()),
        };
        let labels: Vec<_> = self
            .project_classes(project_id)?
            .into_iter()
            .map(|class| Label {
                name: class.name,
                kind: kind.into(),
            })
            .collect();
        let mut names = std::collections::BTreeSet::new();
        if labels.is_empty() || labels.iter().any(|label| !names.insert(&label.name)) {
            return Err(
                "Provide at least one active label and give each label a unique name.".into(),
            );
        }
        let media = self.images(project_id)?;
        if media.is_empty() || media.len() > MAX_IMAGES {
            return Err(format!("A CVAT upload requires 1 to {MAX_IMAGES} images.").into());
        }
        let mut remaining = MAX_BYTES;
        let mut images = Vec::with_capacity(media.len());
        for (index, media) in media.iter().enumerate() {
            let content = read_image(self, media, remaining)?;
            let (extension, mime) = match image::guess_format(&content)? {
                image::ImageFormat::Jpeg => ("jpg", "image/jpeg"),
                image::ImageFormat::Png => ("png", "image/png"),
                image::ImageFormat::WebP => ("webp", "image/webp"),
                _ => return Err("CVAT uploads support JPEG, PNG, and WebP images.".into()),
            };
            remaining -= content.len() as u64;
            images.push(Image {
                id: media.id.clone(),
                filename: format!("{index:06}.{extension}"),
                mime: mime.into(),
                digest: format!("{:x}", Sha256::digest(&content)),
                bytes: content.len() as u64,
            });
        }
        snapshot.commit()?;
        Ok(CvatUploadPlan {
            project_id: project.id,
            project_name: project.name,
            labels,
            images,
        })
    }
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(tag = "stage", rename_all = "snake_case")]
enum Stage {
    Planned,
    Creating,
    Task { task_id: u64 },
    Uploading { task_id: u64 },
    Requested { task_id: u64, request_id: String },
    Finished { task_id: u64, request_id: String },
}

struct Journal<'a> {
    db: Connection,
    project: &'a str,
    server: &'a str,
    account: u64,
    revision: i64,
}

impl Journal<'_> {
    fn advance(&mut self, stage: &Stage) -> Result<()> {
        let changed = self.db.execute(
            "UPDATE cvat_uploads SET stage = ?1, revision = revision + 1
             WHERE project_id = ?2 AND server = ?3 AND account_id = ?4 AND revision = ?5",
            params![
                serde_json::to_string(stage)?,
                self.project,
                self.server,
                self.account,
                self.revision
            ],
        )?;
        if changed != 1 {
            return Err("Another window changed this upload. Refresh the saved upload.".into());
        }
        self.revision += 1;
        Ok(())
    }
}

#[derive(Deserialize)]
struct Page<T> {
    results: Vec<T>,
    next: Option<String>,
}

#[derive(Deserialize)]
struct Task {
    id: u64,
    name: String,
    owner: Option<super::CvatAccount>,
}

#[derive(Deserialize)]
struct DataAccepted {
    rq_id: String,
}

#[derive(Deserialize)]
struct Request {
    id: String,
    status: String,
    operation: Operation,
    owner: Option<super::CvatAccount>,
}

#[derive(Deserialize)]
struct Operation {
    #[serde(rename = "type")]
    kind: String,
    target: String,
    task_id: Option<u64>,
}

impl Request {
    fn is_upload(&self, task_id: u64, account: u64) -> bool {
        self.operation.kind == "create:task"
            && self.operation.target == "task"
            && self.operation.task_id == Some(task_id)
            && self.owner.as_ref().is_some_and(|owner| owner.id == account)
    }
}

impl CvatClient {
    /// Starts a reviewed upload, or advances the saved upload when no new plan is supplied.
    pub fn transfer(
        &self,
        workspace: &Workspace,
        project: &str,
        plan: Option<&CvatUploadPlan>,
    ) -> Result<(CvatConnection, CvatUploadProgress)> {
        let connection = self.check()?;
        let account = connection.account.id;
        let db = workspace.project_writer()?;
        db.execute_batch(JOURNAL)?;
        if let Some(plan) = plan {
            if plan.project_id != project {
                return Err("The reviewed images belong to a different project.".into());
            }
            db.execute(
                "INSERT INTO cvat_uploads (project_id,server,account_id,plan,stage)
                 VALUES (?1,?2,?3,?4,?5) ON CONFLICT(project_id,server,account_id) DO NOTHING",
                params![
                    project,
                    self.base.as_str(),
                    account,
                    serde_json::to_string(plan)?,
                    serde_json::to_string(&Stage::Planned)?
                ],
            )?;
        }
        let (saved_plan, stage, revision): (String, String, i64) = db.query_row(
            "SELECT plan,stage,revision FROM cvat_uploads WHERE project_id=?1 AND server=?2 AND account_id=?3",
            params![project, self.base.as_str(), account],
            |row| Ok((row.get(0)?,row.get(1)?,row.get(2)?)),
        ).optional()?.ok_or("No saved upload for this project, server, and account. Review an upload first.")?;
        let saved_plan: CvatUploadPlan = serde_json::from_str(&saved_plan)?;
        if plan.is_some_and(|plan| plan != &saved_plan) {
            return Err(
                "A different upload is already saved for this project. Use Resume saved upload."
                    .into(),
            );
        }
        let mut journal = Journal {
            db,
            project,
            server: self.base.as_str(),
            account,
            revision,
        };
        let stage = serde_json::from_str(&stage)?;
        let progress = self.advance_upload(workspace, &saved_plan, &mut journal, stage)?;
        Ok((connection, progress))
    }

    fn advance_upload(
        &self,
        workspace: &Workspace,
        plan: &CvatUploadPlan,
        journal: &mut Journal<'_>,
        stage: Stage,
    ) -> Result<CvatUploadProgress> {
        let task_name = format!(
            "{} [VisionStudio {:x}]",
            plan.project_name.chars().take(100).collect::<String>(),
            Sha256::digest(serde_json::to_vec(&(
                journal.server,
                journal.account,
                plan
            ))?)
        );
        let mut reviewed_form = if matches!(stage, Stage::Planned) {
            Some(upload_form(workspace, plan)?)
        } else {
            None
        };
        let stage = match stage {
            Stage::Planned => {
                journal.advance(&Stage::Creating)?;
                let result: Result<Task> = self.send(
                    self.http
                        .post(self.base.join("api/tasks")?)
                        .json(&serde_json::json!({"name": task_name, "labels": plan.labels})),
                );
                let task = match result {
                    Ok(task) => task,
                    Err(error) => {
                        if is_rejected(error.as_ref()) {
                            journal.advance(&Stage::Planned)?;
                        }
                        return Err(error);
                    }
                };
                let stage = Stage::Task {
                    task_id: validate_task(task, &task_name, journal.account)?,
                };
                journal.advance(&stage)?;
                stage
            }
            Stage::Creating => {
                let mut url = self.base.join("api/tasks")?;
                url.query_pairs_mut().append_pair("name", &task_name);
                let page: Page<Task> = self.send(self.http.get(url))?;
                let task_id = match (page.results.len(), page.next) {
                    (1, None) => validate_task(page.results.into_iter().next().unwrap(), &task_name, journal.account)?,
                    _ => return Err("CVAT task creation is unconfirmed. Check the task list in CVAT before taking further action.".into()),
                };
                let stage = Stage::Task { task_id };
                journal.advance(&stage)?;
                stage
            }
            stage => stage,
        };

        let (task_id, request_id) = match stage {
            Stage::Task { task_id } => {
                let form = match reviewed_form.take() {
                    Some(form) => form,
                    None => upload_form(workspace, plan)?,
                };
                journal.advance(&Stage::Uploading { task_id })?;
                let result: Result<DataAccepted> = self.send(
                    self.http
                        .post(self.base.join(&format!("api/tasks/{task_id}/data/"))?)
                        .timeout(Duration::from_secs(120))
                        .multipart(form),
                );
                let accepted = match result {
                    Ok(accepted) => accepted,
                    Err(error) => {
                        if is_rejected(error.as_ref()) {
                            journal.advance(&Stage::Task { task_id })?;
                        }
                        return Err(error);
                    }
                };
                save_request(journal, task_id, accepted.rq_id)?
            }
            Stage::Uploading { task_id } => {
                let page: Page<Request> = self.get(&format!(
                    "api/requests?task_id={task_id}&action=create&target=task"
                ))?;
                let mut candidates = page
                    .results
                    .into_iter()
                    .filter(|request| request.is_upload(task_id, journal.account));
                match (candidates.next(), candidates.next(), page.next) {
                    (Some(request), None, None) => save_request(journal, task_id, request.id)?,
                    _ => return Err(format!("CVAT has not confirmed the upload for task {task_id}. Check the task on the server before sending any files again.").into()),
                }
            }
            Stage::Requested {
                task_id,
                request_id,
            } => (task_id, request_id),
            Stage::Finished {
                task_id,
                request_id,
            } => {
                return Ok(CvatUploadProgress {
                    task_id,
                    request_id,
                    status: "finished".into(),
                })
            }
            Stage::Planned | Stage::Creating => unreachable!("task has been reconciled"),
        };
        let request: Request = self.send(self.http.get(request_url(&self.base, &request_id)?))?;
        if request.id != request_id || !request.is_upload(task_id, journal.account) {
            return Err("CVAT returned a request that does not belong to this upload.".into());
        }
        if request.status == "finished" {
            journal.advance(&Stage::Finished {
                task_id,
                request_id: request_id.clone(),
            })?;
        }
        Ok(CvatUploadProgress {
            task_id,
            request_id,
            status: request.status,
        })
    }
}

fn validate_task(task: Task, expected_name: &str, account: u64) -> Result<u64> {
    if task.id == 0
        || task.name != expected_name
        || task.owner.is_none_or(|owner| owner.id != account)
    {
        return Err("CVAT did not return the expected task.".into());
    }
    Ok(task.id)
}

fn is_rejected(error: &(dyn std::error::Error + Send + Sync + 'static)) -> bool {
    error.downcast_ref::<HttpFailure>().is_some_and(|error| {
        matches!(
            error.0,
            StatusCode::UNAUTHORIZED | StatusCode::FORBIDDEN | StatusCode::PAYLOAD_TOO_LARGE
        )
    })
}

fn save_request(
    journal: &mut Journal<'_>,
    task_id: u64,
    request_id: String,
) -> Result<(u64, String)> {
    if request_id.trim().is_empty() {
        return Err("CVAT did not return an upload request ID. Use Resume saved upload.".into());
    }
    journal.advance(&Stage::Requested {
        task_id,
        request_id: request_id.clone(),
    })?;
    Ok((task_id, request_id))
}

fn request_url(base: &Url, id: &str) -> Result<Url> {
    if id.is_empty() || matches!(id, "." | "..") {
        return Err("The saved CVAT request ID is invalid.".into());
    }
    let mut url = base.join("api/requests/")?;
    url.path_segments_mut()
        .map_err(|_| "Invalid CVAT server URL.")?
        .pop_if_empty()
        .push(id);
    Ok(url)
}

fn read_image(workspace: &Workspace, media: &Media, limit: u64) -> Result<Vec<u8>> {
    let path = workspace.asset_path(&media.file_path)?;
    let mut content = Vec::new();
    File::open(path)?
        .take(limit + 1)
        .read_to_end(&mut content)?;
    if content.len() as u64 > limit {
        return Err("A CVAT upload can include at most 32 MiB of image data.".into());
    }
    Ok(content)
}

fn upload_form(workspace: &Workspace, plan: &CvatUploadPlan) -> Result<Form> {
    let images: std::collections::BTreeMap<_, _> = workspace
        .images(&plan.project_id)?
        .into_iter()
        .map(|media| (media.id.clone(), media))
        .collect();
    let mut form = Form::new()
        .text("image_quality", "85")
        .text("sorting_method", "lexicographical");
    let mut remaining = MAX_BYTES;
    for (index, image) in plan.images.iter().enumerate() {
        let media = images
            .get(&image.id)
            .ok_or("A reviewed image is no longer in the project.")?;
        let content = read_image(workspace, media, remaining)?;
        if image.bytes != content.len() as u64
            || image.digest != format!("{:x}", Sha256::digest(&content))
        {
            return Err(
                "A reviewed image changed. The saved upload requires the original bytes.".into(),
            );
        }
        remaining -= content.len() as u64;
        form = form.part(
            format!("client_files[{index}]"),
            Part::bytes(content)
                .file_name(image.filename.clone())
                .mime_str(&image.mime)?,
        );
    }
    Ok(form)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufRead, BufReader, Write};
    use std::net::{TcpListener, TcpStream};
    use std::time::Instant;

    fn populated(root: &std::path::Path) -> Result<(Workspace, String)> {
        crate::create_workspace(root)?;
        let workspace = Workspace::open(root)?;
        let project = workspace.create_project(
            "Vehicles",
            crate::ProjectTemplate::Detection,
            &["Car", "Bus"],
        )?;
        let db = Connection::open(root.join("vision_studio.db"))?;
        for id in ["a", "b"] {
            let path = format!("storage/{id}.png");
            image::RgbImage::new(3, 2).save(root.join(&path))?;
            db.execute(
                "INSERT INTO media_assets VALUES (?1,?2,'same.png',?3,'image/png',3,2,'unannotated',CURRENT_TIMESTAMP)",
                params![id, project, path],
            )?;
        }
        Ok((workspace, project))
    }

    #[test]
    fn plan_maps_active_labels_and_distinct_image_names_and_detects_changed_bytes() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        let (workspace, project) = populated(&root)?;
        assert!(workspace.plan_cvat_upload("missing").is_err());
        let plan = workspace.plan_cvat_upload(&project)?;
        assert_eq!(plan.project_name(), "Vehicles");
        assert_eq!(plan.labels().collect::<Vec<_>>(), ["Bus", "Car"]);
        assert_eq!(plan.image_count(), 2);
        assert!(plan.byte_count() > 0);
        assert_eq!(plan.images[0].filename, "000000.png");
        assert_eq!(plan.images[1].filename, "000001.png");
        assert_eq!(plan.labels[0].kind, "rectangle");
        assert_eq!(
            serde_json::from_str::<CvatUploadPlan>(&serde_json::to_string(&plan)?)?,
            plan
        );
        assert!(upload_form(&workspace, &plan).is_ok());

        image::RgbImage::new(10, 2).save(root.join("storage/a.png"))?;
        assert!(upload_form(&workspace, &plan)
            .unwrap_err()
            .to_string()
            .contains("changed"));
        let base = Url::parse("https://example.test/cvat/")?;
        let url = request_url(&base, "create:task-1?other/path")?;
        assert_eq!(
            url.path(),
            "/cvat/api/requests/create:task-1%3Fother%2Fpath"
        );
        assert!(url.query().is_none());
        Ok(())
    }

    #[test]
    fn only_one_worker_can_claim_a_saved_transition() -> Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        let (workspace, project) = populated(&root)?;
        let server = "https://cvat.example.test/";
        let db = workspace.project_writer()?;
        db.execute_batch(JOURNAL)?;
        db.execute(
            "INSERT INTO cvat_uploads (project_id,server,account_id,plan,stage) VALUES (?1,?2,9,'{}','{}')",
            params![project, server],
        )?;
        let mut first = Journal {
            db,
            project: &project,
            server,
            account: 9,
            revision: 0,
        };
        let mut second = Journal {
            db: workspace.project_writer()?,
            project: &project,
            server,
            account: 9,
            revision: 0,
        };
        first.advance(&Stage::Creating)?;
        assert!(second
            .advance(&Stage::Creating)
            .unwrap_err()
            .to_string()
            .contains("Another window"));
        assert!(is_rejected(&HttpFailure(StatusCode::UNAUTHORIZED)));
        assert!(!is_rejected(&HttpFailure(StatusCode::CONFLICT)));
        Ok(())
    }

    #[test]
    #[ignore = "requires access to a local TCP socket"]
    fn reconnects_after_lost_task_and_upload_responses_without_repeating_writes() -> Result<()> {
        exercise_upload(true)
    }

    #[test]
    #[ignore = "requires access to a local TCP socket"]
    fn saves_an_accepted_upload_and_reopens_its_finished_task() -> Result<()> {
        exercise_upload(false)
    }

    #[test]
    #[ignore = "requires a disposable deployed CVAT server and a test write token"]
    fn live_cvat_smoke_creates_a_task_and_discovers_its_jobs() -> Result<()> {
        let server = std::env::var("VISIONSTUDIO_CVAT_SMOKE_SERVER")?;
        if std::env::var("VISIONSTUDIO_TEST_DISPOSABLE_CVAT").as_deref() != Ok("1") {
            return Err("Set VISIONSTUDIO_TEST_DISPOSABLE_CVAT=1 for a disposable server.".into());
        }
        let token = std::env::var("CVAT_ACCESS_TOKEN")?;
        let client = CvatClient::connect(&server, &token)?;
        if !super::super::is_loopback(&client.base) {
            return Err("The CVAT smoke test requires a loopback server.".into());
        }

        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        let (workspace, project) = populated(&root)?;
        let plan = workspace.plan_cvat_upload(&project)?;
        let (_, mut progress) = client.transfer(&workspace, &project, Some(&plan))?;
        let deadline = Instant::now() + Duration::from_secs(90);
        while matches!(progress.status.as_str(), "queued" | "started") && Instant::now() < deadline
        {
            std::thread::sleep(Duration::from_secs(2));
            let (_, next) = client.transfer(&Workspace::open(&root)?, &project, None)?;
            assert_eq!(next.task_id, progress.task_id);
            assert_eq!(next.request_id, progress.request_id);
            progress = next;
        }
        assert_eq!(progress.status, "finished");
        let jobs = client.jobs_for_task(progress.task_id)?;
        assert!(
            !jobs.is_empty(),
            "CVAT returned no jobs for the uploaded images"
        );
        assert!(client
            .job_url(&jobs[0])?
            .ends_with(&format!("/tasks/{}/jobs/{}", progress.task_id, jobs[0].id)));
        Ok(())
    }

    fn exercise_upload(interrupted: bool) -> Result<()> {
        const REQUEST: &str = "action=create&target=task&target_id=17";
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        let (workspace, project) = populated(&root)?;
        let plan = workspace.plan_cvat_upload(&project)?;
        let listener = TcpListener::bind("127.0.0.1:0")?;
        listener.set_nonblocking(true)?;
        let server = format!("http://{}/cvat/", listener.local_addr()?);
        let fixture = std::thread::spawn(move || {
            let mut task_name = String::new();
            let steps: &[&str] = if interrupted {
                &[
                    "check",
                    "account",
                    "create",
                    "check",
                    "account",
                    "find_task",
                    "upload",
                    "check",
                    "account",
                    "find_request",
                    "queued",
                    "check",
                    "account",
                    "finished",
                    "check",
                    "account",
                ]
            } else {
                &[
                    "check", "account", "create", "upload", "queued", "check", "account",
                    "finished", "check", "account",
                ]
            };
            for &step in steps {
                let mut stream = accept(&listener);
                let (method, target, body) = request(&mut stream);
                let url = Url::parse(&format!("http://localhost{target}")).unwrap();
                let status = |status| {
                    serde_json::json!({
                        "id":REQUEST, "status":status, "owner":{"id":9,"username":"reviewer"},
                        "operation":{"type":"create:task","target":"task","task_id":17},
                    })
                };
                let reply = match step {
                    "check" => {
                        assert_eq!(
                            (method.as_str(), url.path()),
                            ("GET", "/cvat/api/server/about")
                        );
                        serde_json::json!({"version":"2.82.0"})
                    }
                    "account" => {
                        assert_eq!(
                            (method.as_str(), url.path()),
                            ("GET", "/cvat/api/users/self")
                        );
                        serde_json::json!({"id":9,"username":"reviewer"})
                    }
                    "create" => {
                        assert_eq!((method.as_str(), url.path()), ("POST", "/cvat/api/tasks"));
                        let task: serde_json::Value = serde_json::from_slice(&body).unwrap();
                        task_name = task["name"].as_str().unwrap().to_owned();
                        assert!(task_name.starts_with("Vehicles [VisionStudio "));
                        assert_eq!(
                            task["labels"][0],
                            serde_json::json!({"name":"Bus","type":"rectangle"})
                        );
                        if interrupted {
                            continue;
                        }
                        serde_json::json!({"id":17,"name":task_name,
                            "owner":{"id":9,"username":"reviewer"}})
                    }
                    "find_task" => {
                        assert_eq!((method.as_str(), url.path()), ("GET", "/cvat/api/tasks"));
                        assert_eq!(
                            url.query_pairs().find(|(key, _)| key == "name").unwrap().1,
                            task_name
                        );
                        serde_json::json!({"next":null,"results":[{"id":17,"name":task_name,
                            "owner":{"id":9,"username":"reviewer"}}]})
                    }
                    "upload" => {
                        assert_eq!(
                            (method.as_str(), url.path()),
                            ("POST", "/cvat/api/tasks/17/data/")
                        );
                        let text = String::from_utf8_lossy(&body);
                        assert!(text.contains("name=\"client_files[0]\"; filename=\"000000.png\""));
                        assert!(text.contains("name=\"client_files[1]\"; filename=\"000001.png\""));
                        assert!(text.contains("lexicographical"));
                        assert!(body.windows(8).any(|bytes| bytes == b"\x89PNG\r\n\x1a\n"));
                        if interrupted {
                            continue;
                        }
                        serde_json::json!({"rq_id":REQUEST})
                    }
                    "find_request" => {
                        assert_eq!((method.as_str(), url.path()), ("GET", "/cvat/api/requests"));
                        assert!(url
                            .query_pairs()
                            .any(|(key, value)| key == "task_id" && value == "17"));
                        serde_json::json!({"next":null,"results":[status("queued")]})
                    }
                    "queued" | "finished" => {
                        assert_eq!(method, "GET");
                        assert_eq!(url.path(), format!("/cvat/api/requests/{REQUEST}"));
                        status(step)
                    }
                    _ => unreachable!(),
                };
                let reply = serde_json::to_vec(&reply).unwrap();
                let status = match step {
                    "create" => "201 Created",
                    "upload" => "202 Accepted",
                    _ => "200 OK",
                };
                write!(stream, "HTTP/1.1 {status}\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n", reply.len()).unwrap();
                stream.write_all(&reply).unwrap();
            }
        });

        let client = CvatClient::connect(&server, "fixture-token")?;
        let reopen = || Workspace::open(&root);
        let (_, queued) = if interrupted {
            assert!(client.transfer(&workspace, &project, Some(&plan)).is_err());
            assert!(client.transfer(&reopen()?, &project, None).is_err());
            client.transfer(&reopen()?, &project, None)?
        } else {
            client.transfer(&workspace, &project, Some(&plan))?
        };
        assert_eq!(queued.task_id, 17);
        assert_eq!(queued.request_id, REQUEST);
        assert_eq!(queued.status, "queued");
        let (_, finished) = client.transfer(&reopen()?, &project, None)?;
        assert_eq!(finished.status, "finished");
        assert_eq!(client.transfer(&reopen()?, &project, None)?.1, finished);
        fixture.join().unwrap();
        Ok(())
    }

    fn accept(listener: &TcpListener) -> TcpStream {
        let deadline = Instant::now() + Duration::from_secs(10);
        loop {
            match listener.accept() {
                Ok((stream, _)) => {
                    stream.set_nonblocking(false).unwrap();
                    stream
                        .set_read_timeout(Some(Duration::from_secs(3)))
                        .unwrap();
                    return stream;
                }
                Err(error)
                    if error.kind() == std::io::ErrorKind::WouldBlock
                        && Instant::now() < deadline =>
                {
                    std::thread::sleep(Duration::from_millis(5));
                }
                Err(error) => panic!("Expected a CVAT HTTP request: {error}"),
            }
        }
    }

    fn request(stream: &mut TcpStream) -> (String, String, Vec<u8>) {
        let mut reader = BufReader::new(stream);
        let mut first = String::new();
        reader.read_line(&mut first).unwrap();
        let mut request = first.split_whitespace();
        let method = request.next().unwrap().to_owned();
        let target = request.next().unwrap().to_owned();
        let mut size = 0;
        let mut auth = false;
        loop {
            let mut line = String::new();
            reader.read_line(&mut line).unwrap();
            if line.trim().is_empty() {
                break;
            }
            let (header, value) = line.split_once(':').unwrap();
            if header.eq_ignore_ascii_case("Content-Length") {
                size = value.trim().parse().unwrap();
            }
            if header.eq_ignore_ascii_case("Authorization") {
                auth = value.trim() == "Bearer fixture-token";
            }
        }
        assert!(auth);
        let mut body = vec![0; size];
        reader.read_exact(&mut body).unwrap();
        (method, target, body)
    }
}
