use std::path::PathBuf;
use std::sync::mpsc::{self, Receiver, Sender};
use std::thread;

use eframe::egui;
use serde_json::Value;
use vision_studio_engine::{
    PythonJobClient, PythonJobReference, PythonTrainingJob, TrainingJobRequest, Workspace,
};

enum Request {
    Refresh {
        workspace: PathBuf,
        project_id: String,
        api_url: String,
    },
    Submit {
        workspace: PathBuf,
        project_id: String,
        api_url: String,
        name: String,
        config_yaml: String,
        demo_mode: bool,
    },
    Cancel {
        workspace: PathBuf,
        api_url: String,
        reference: PythonJobReference,
    },
}

struct JobView {
    api_url: String,
    job: PythonTrainingJob,
    cursor: u64,
    events: Vec<Value>,
}

struct Response {
    jobs: Option<Vec<JobView>>,
    message: Option<String>,
    error: Option<String>,
}

pub struct JobCenterDialog {
    api_url: String,
    run_name: String,
    config_yaml: String,
    demo_mode: bool,
    jobs: Vec<JobView>,
    message: Option<String>,
    error: Option<String>,
    busy: bool,
    requests: Sender<Request>,
    responses: Receiver<Response>,
}

impl JobCenterDialog {
    pub fn new(ctx: egui::Context) -> Self {
        let (request_tx, request_rx) = mpsc::channel();
        let (response_tx, response_rx) = mpsc::channel();
        thread::spawn(move || {
            while let Ok(request) = request_rx.recv() {
                let result = execute(request);
                if response_tx.send(result).is_err() {
                    break;
                }
                ctx.request_repaint();
            }
        });
        Self {
            api_url: "http://127.0.0.1:8000/".into(),
            run_name: "Baseline training".into(),
            config_yaml: "epochs: 1\nbatch: 8".into(),
            demo_mode: false,
            jobs: Vec::new(),
            message: None,
            error: None,
            busy: false,
            requests: request_tx,
            responses: response_rx,
        }
    }

    pub fn show(
        &mut self,
        ctx: &egui::Context,
        workspace: Option<&PathBuf>,
        project_id: Option<&str>,
    ) -> bool {
        while let Ok(response) = self.responses.try_recv() {
            self.busy = false;
            if let Some(jobs) = response.jobs {
                self.jobs = jobs;
            }
            self.message = response.message;
            self.error = response.error;
        }

        let mut open = true;
        let mut close_requested = false;
        egui::Window::new("Python training jobs")
            .id(egui::Id::new("python_training_jobs"))
            .open(&mut open)
            .collapsible(false)
            .resizable(true)
            .default_width(620.0)
            .show(ctx, |ui| {
                if ui.button("Close job center").clicked() {
                    close_requested = true;
                }
                ui.label("Connect to the Python API that owns this project's dataset and model runs.");
                ui.horizontal(|ui| {
                    ui.label("API URL");
                    ui.text_edit_singleline(&mut self.api_url);
                    if ui
                        .add_enabled(!self.busy, egui::Button::new("Reconnect / refresh"))
                        .clicked()
                    {
                        self.refresh(workspace, project_id);
                    }
                });
                ui.label(format!(
                    "Project ID: {} (must also exist in the Python API catalog)",
                    project_id.unwrap_or("Select a project to use training jobs.")
                ));
                ui.separator();
                ui.label("Submit a training job");
                ui.horizontal(|ui| {
                    ui.label("Run name");
                    ui.text_edit_singleline(&mut self.run_name);
                });
                ui.label("Training configuration (YAML)");
                ui.add(
                    egui::TextEdit::multiline(&mut self.config_yaml)
                        .desired_rows(3)
                        .desired_width(f32::INFINITY),
                );
                ui.checkbox(&mut self.demo_mode, "Run demo job (no ML runtime required)");
                if ui
                    .add_enabled(
                        !self.busy
                            && !self.run_name.trim().is_empty()
                            && !self.config_yaml.trim().is_empty(),
                        egui::Button::new("Submit training job"),
                    )
                    .clicked()
                {
                    self.submit(workspace, project_id);
                }
                if self.busy {
                    ui.label("Contacting Python API…");
                }
                if let Some(error) = &self.error {
                    ui.colored_label(egui::Color32::LIGHT_RED, error);
                }
                if let Some(message) = &self.message {
                    ui.label(message);
                }
                ui.separator();
                ui.heading(format!("Jobs ({})", self.jobs.len()));
                if self.jobs.is_empty() {
                    ui.label("No jobs loaded. Reconnect to list jobs saved by the Python API.");
                }
                let mut cancel_job_id = None;
                egui::ScrollArea::vertical()
                    .max_height(280.0)
                    .show(ui, |ui| {
                        for item in &self.jobs {
                            ui.group(|ui| {
                                ui.horizontal(|ui| {
                                    ui.strong(&item.job.name);
                                    ui.label(format!("{} · attempt {}", item.job.status, item.job.attempt));
                                    if ui
                                        .add_enabled(
                                            !self.busy
                                                && !matches!(
                                                    item.job.status.as_str(),
                                                    "completed" | "failed" | "cancelled"
                                                ),
                                            egui::Button::new("Cancel"),
                                        )
                                        .clicked()
                                    {
                                        cancel_job_id = Some(item.job.id.clone());
                                    }
                                });
                                ui.label(format!("Job ID: {}", item.job.id));
                                ui.label(format!(
                                    "Execution: {} · dataset: {}",
                                    item.job.execution_mode,
                                    item.job.dataset_version_id.as_deref().unwrap_or("not pinned")
                                ));
                                if let Some(checkpoint) = &item.job.checkpoint_path {
                                    ui.label(format!("Checkpoint: {checkpoint}"));
                                }
                                if let Some(error) = &item.job.error_message {
                                    ui.colored_label(egui::Color32::LIGHT_RED, error);
                                }
                                if let Some(metric) = item.job.metrics_history.last() {
                                    ui.label(format!("Latest metrics: {metric}"));
                                }
                                ui.label(format!(
                                    "Saved event cursor: {} · new events: {}",
                                    item.cursor,
                                    item.events.len()
                                ));
                                for event in item.events.iter().take(3) {
                                    ui.small(event.to_string());
                                }
                            });
                        }
                    });
                if let Some(job_id) = cancel_job_id {
                    self.cancel(workspace, &job_id);
                }
            });
        if close_requested {
            open = false;
        }
        open
    }

    fn refresh(&mut self, workspace: Option<&PathBuf>, project_id: Option<&str>) {
        let (Some(workspace), Some(project_id)) = (workspace, project_id) else {
            self.error = Some("Open a writable workspace and select a project first.".into());
            return;
        };
        self.dispatch(Request::Refresh {
            workspace: workspace.clone(),
            project_id: project_id.into(),
            api_url: self.api_url.trim().into(),
        });
    }

    fn submit(&mut self, workspace: Option<&PathBuf>, project_id: Option<&str>) {
        let (Some(workspace), Some(project_id)) = (workspace, project_id) else {
            self.error = Some("Open a writable workspace and select a project first.".into());
            return;
        };
        self.dispatch(Request::Submit {
            workspace: workspace.clone(),
            project_id: project_id.into(),
            api_url: self.api_url.trim().into(),
            name: self.run_name.trim().into(),
            config_yaml: self.config_yaml.clone(),
            demo_mode: self.demo_mode,
        });
    }

    fn cancel(&mut self, workspace: Option<&PathBuf>, job_id: &str) {
        let Some(workspace) = workspace else {
            self.error = Some("Open the workspace that owns this job before cancelling it.".into());
            return;
        };
        let Some(job) = self.jobs.iter().find(|job| job.job.id == job_id) else {
            self.error = Some("The selected Python job is no longer loaded.".into());
            return;
        };
        let reference = PythonJobReference {
            api_base_url: job.api_url.clone(),
            job_id: job.job.id.clone(),
            project_id: job.job.project_id.clone(),
            name: job.job.name.clone(),
            status: job.job.status.clone(),
            event_cursor: job.cursor,
            checkpoint_path: job.job.checkpoint_path.clone(),
        };
        let api_url = job.api_url.clone();
        self.dispatch(Request::Cancel {
            workspace: workspace.clone(),
            api_url,
            reference,
        });
    }

    fn dispatch(&mut self, request: Request) {
        self.error = None;
        self.message = None;
        match self.requests.send(request) {
            Ok(()) => self.busy = true,
            Err(error) => self.error = Some(format!("The Python job worker stopped: {error}")),
        }
    }
}

fn execute(request: Request) -> Response {
    match execute_inner(request) {
        Ok((jobs, message)) => Response {
            jobs: Some(jobs),
            message: Some(message),
            error: None,
        },
        Err(error) => Response { jobs: None, message: None, error: Some(error) },
    }
}

fn execute_inner(request: Request) -> Result<(Vec<JobView>, String), String> {
    match request {
        Request::Refresh { workspace, project_id, api_url } => {
            let client = PythonJobClient::new(&api_url).map_err(|error| error.to_string())?;
            let workspace = Workspace::open(&workspace).map_err(|error| error.to_string())?;
            let views = load_jobs(&workspace, &client, &project_id, &api_url)?;
            Ok((views, "Job list and missed events reconnected.".into()))
        }
        Request::Submit {
            workspace, project_id, api_url, name, config_yaml, demo_mode,
        } => {
            let client = PythonJobClient::new(&api_url).map_err(|error| error.to_string())?;
            let workspace = Workspace::open(&workspace).map_err(|error| error.to_string())?;
            let job = client
                .submit(&project_id, &TrainingJobRequest {
                    name,
                    model_variant: "yolov8n.pt".into(),
                    config_yaml,
                    demo_mode,
                    dataset_version_id: None,
                })
                .map_err(|error| error.to_string())?;
            workspace
                .save_python_job(&api_url, &job, 0)
                .map_err(|error| error.to_string())?;
            Ok((
                load_jobs(&workspace, &client, &project_id, &api_url)?,
                "Training job submitted and saved in this workspace.".into(),
            ))
        }
        Request::Cancel { workspace, api_url, reference } => {
            let client = PythonJobClient::new(&api_url).map_err(|error| error.to_string())?;
            let workspace = Workspace::open(&workspace).map_err(|error| error.to_string())?;
            let result = client
                .cancel(&reference.job_id)
                .map_err(|error| error.to_string())?;
            let mut job = client.get(&reference.job_id).map_err(|error| error.to_string())?;
            job.status = result.status;
            let (batch, reset_cursor) =
                fetch_events(&client, &job.id, reference.event_cursor)?;
            if reset_cursor {
                workspace
                    .reset_python_job_cursor(
                        &api_url,
                        &reference.job_id,
                        &reference.project_id,
                        0,
                    )
                    .map_err(|error| error.to_string())?;
            }
            workspace
                .update_python_job(&api_url, &job, batch.next_cursor)
                .map_err(|error| error.to_string())?;
            Ok((
                load_jobs(&workspace, &client, &reference.project_id, &api_url)?,
                result.message,
            ))
        }
    }
}

fn load_jobs(
    workspace: &Workspace,
    client: &PythonJobClient,
    project_id: &str,
    api_url: &str,
) -> Result<Vec<JobView>, String> {
    let jobs = client.list(project_id).map_err(|error| error.to_string())?;
    let references = workspace
        .python_job_references(project_id)
        .map_err(|error| error.to_string())?;
    let mut views = Vec::with_capacity(jobs.len());
    for job in jobs {
        let cursor = references
            .iter()
            .find(|reference| reference.job_id == job.id && reference.api_base_url == api_url)
            .map_or(0, |reference| reference.event_cursor);
        workspace
            .save_python_job(api_url, &job, cursor)
            .map_err(|error| error.to_string())?;
        let (batch, reset_cursor) = fetch_events(client, &job.id, cursor)?;
        if reset_cursor {
            workspace
                .reset_python_job_cursor(api_url, &job.id, project_id, 0)
                .map_err(|error| error.to_string())?;
        }
        let mut latest = job;
        latest.status = batch
            .snapshot
            .get("status")
            .and_then(Value::as_str)
            .unwrap_or(&latest.status)
            .into();
        latest.checkpoint_path = batch
            .snapshot
            .get("checkpoint_path")
            .and_then(Value::as_str)
            .map(str::to_owned)
            .or(latest.checkpoint_path);
        latest.error_message = batch
            .snapshot
            .get("error")
            .and_then(Value::as_str)
            .map(str::to_owned)
            .or(latest.error_message);
        workspace
            .update_python_job(api_url, &latest, batch.next_cursor)
            .map_err(|error| error.to_string())?;
        views.push(JobView {
            api_url: api_url.into(),
            job: latest,
            cursor: batch.next_cursor,
            events: batch.events,
        });
    }
    Ok(views)
}

fn fetch_events(
    client: &PythonJobClient,
    job_id: &str,
    cursor: u64,
) -> Result<(vision_studio_engine::TrainingJobEventBatch, bool), String> {
    match client.events_after(job_id, cursor) {
        Ok(batch) => Ok((batch, false)),
        Err(error) if cursor > 0 && error.to_string().contains("event cursor is ahead") => {
            client
                .events_after(job_id, 0)
                .map(|batch| (batch, true))
                .map_err(|error| error.to_string())
        }
        Err(error) => Err(error.to_string()),
    }
}
