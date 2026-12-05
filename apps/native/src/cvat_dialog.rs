use std::path::PathBuf;
use std::sync::{
    mpsc::{self, Receiver, TryRecvError},
    Arc,
};

use eframe::egui::{self, Id};
use zeroize::{Zeroize, Zeroizing};

use crate::cvat_credentials::{self, CredentialAction, CredentialResult};
use vision_studio_engine::{
    cvat::{CvatClient, CvatConnection, CvatJob, CvatUploadPlan, CvatUploadProgress},
    Workspace,
};

pub struct CvatDialog {
    server: String,
    token: Zeroizing<String>,
    task: String,
    focus_server: bool,
    focus_review: bool,
    project: Option<(PathBuf, String)>,
    review: Option<Arc<CvatUploadPlan>>,
    pending: Option<Receiver<vision_studio_engine::Result<WorkResult>>>,
    result: Option<CheckedTask>,
    error: Option<String>,
    credential_notice: Option<&'static str>,
}

struct CheckedTask {
    connection: CvatConnection,
    task_id: Option<u64>,
    jobs: Vec<(CvatJob, String)>,
    upload: Option<CvatUploadProgress>,
}

enum WorkResult {
    Checked(CheckedTask),
    Review(CvatUploadPlan),
    Credential(CredentialResult),
}

impl Default for CvatDialog {
    fn default() -> Self {
        Self {
            server: "http://localhost:8080".into(),
            token: Zeroizing::new(String::new()),
            task: String::new(),
            focus_server: true,
            focus_review: false,
            project: None,
            review: None,
            pending: None,
            result: None,
            error: None,
            credential_notice: None,
        }
    }
}

impl CvatDialog {
    pub fn for_project(project: Option<(PathBuf, String)>) -> Self {
        Self {
            project,
            ..Self::default()
        }
    }

    pub fn show(&mut self, ctx: &egui::Context, ime_active: bool) -> bool {
        self.poll();
        let response = egui::Modal::new(Id::new(crate::commands::COMMAND_MODAL)).show(ctx, |ui| {
            ui.set_width(400.0);
            let interactive = !ui.is_sizing_pass() && !ime_active;
            ui.heading("CVAT Community");
            let server_id = Id::new("cvat_server");
            if interactive && std::mem::take(&mut self.focus_server) {
                ui.memory_mut(|memory| memory.request_focus(server_id));
            }
            let changed = ui
                .add_enabled_ui(self.pending.is_none(), |ui| {
                    let server = field(ui, "Server URL", &mut self.server, server_id, false);
                    let token = field(
                        ui,
                        "Personal access token",
                        &mut self.token,
                        Id::new("cvat_token"),
                        true,
                    );
                    let task = field(
                        ui,
                        "Existing task ID (optional)",
                        &mut self.task,
                        Id::new("cvat_task"),
                        false,
                    );
                    (server.changed(), token.changed() || task.changed())
                })
                .inner;
            self.handle_field_changes(changed.0, changed.1);

            let check = ui.add_enabled(
                self.pending.is_none(),
                egui::Button::new("Check connection"),
            );
            if interactive && check.clicked() {
                self.start(ctx);
            }
            if self.project.is_some() {
                let review_button = ui.add_enabled(
                    self.pending.is_none(), egui::Button::new("Review project upload")
                );
                if interactive && std::mem::take(&mut self.focus_review) {
                    review_button.request_focus();
                }
                if interactive && review_button.clicked() {
                    self.start_review(ctx);
                }
                if ui
                    .add_enabled(
                        self.pending.is_none(),
                        egui::Button::new("Resume saved upload"),
                    )
                    .clicked()
                    && interactive
                {
                    self.start_transfer(ctx, None);
                }
            }
            if let Some(review) = self.review.clone() {
                ui.label(format!("Destination: {}", self.server.trim()));
                ui.label("This creates a standalone CVAT task with the project's images and active labels.");
                ui.label(format!(
                    "{} · {} images · {:.1} MiB",
                    review.project_name(),
                    review.image_count(),
                    review.byte_count() as f64 / (1024.0 * 1024.0)
                ));
                ui.label(format!(
                    "Labels: {}",
                    review.labels().collect::<Vec<_>>().join(", ")
                ));
                if ui
                    .add_enabled(
                        self.pending.is_none(),
                        egui::Button::new("Confirm upload to CVAT"),
                    )
                    .clicked()
                    && interactive
                {
                    self.start_transfer(ctx, Some(review));
                }
            }
            if self.pending.is_some() {
                ui.spinner();
                ui.label("Working on CVAT…");
            }
            if let Some(result) = &self.result {
                ui.label(format!(
                    "CVAT {} · signed in as {}",
                    result.connection.version, result.connection.account.username
                ));
                if let Some(upload) = &result.upload {
                    ui.label(format!(
                        "Task {} · upload {} · {}",
                        upload.task_id, upload.request_id, upload.status
                    ));
                    if matches!(upload.status.as_str(), "queued" | "started") {
                        ui.label("Use Resume saved upload to refresh the request status.");
                    }
                }
                if let Some(task_id) = result.task_id {
                    ui.label(format!("Jobs for task {task_id}"));
                    if result.jobs.is_empty()
                        && result
                            .upload
                            .as_ref()
                            .is_none_or(|upload| upload.status == "finished")
                    {
                        ui.label("This task has no visible jobs.");
                    }
                    egui::ScrollArea::vertical()
                        .max_height(240.0)
                        .show(ui, |ui| {
                            for (job, url) in &result.jobs {
                                let title =
                                    format!("Open job {} · {} · {}", job.id, job.stage, job.state);
                                if ui.button(title).clicked() && interactive {
                                    ctx.open_url(egui::OpenUrl::new_tab(url.clone()));
                                }
                            }
                        });
                }
            }
            ui.separator();
            ui.label("Saved token for this server");
            ui.horizontal_wrapped(|ui| {
                let mut button = |title| {
                    ui.add_enabled(self.pending.is_none(), egui::Button::new(title)).clicked()
                        && interactive
                };
                if button("Load token") {
                    self.start_credential(ctx, CredentialAction::Load);
                } else if button("Save token") {
                    self.start_credential(ctx, CredentialAction::Save(self.token.clone()));
                } else if button("Forget token") {
                    self.start_credential(ctx, CredentialAction::Forget);
                }
            });
            if let Some(notice) = self.credential_notice {
                ui.label(notice);
            }
            if let Some(error) = &self.error {
                ui.label(error);
            }
            ui.button("Close").clicked() && interactive
        });
        !ime_active && (response.inner || response.should_close())
    }

    fn start(&mut self, ctx: &egui::Context) {
        self.result = None;
        let task_id = match task_id(&self.task) {
            Ok(id) => id,
            Err(error) => {
                self.error = Some(error.into());
                return;
            }
        };
        let server = self.server.clone();
        let token = self.token.clone();
        self.start_worker(ctx, move || {
            check_task(&server, &token, task_id).map(WorkResult::Checked)
        });
    }

    fn start_review(&mut self, ctx: &egui::Context) {
        let Some((root, project)) = self.project.clone() else {
            return;
        };
        self.review = None;
        self.start_worker(ctx, move || {
            Workspace::open(&root)?
                .plan_cvat_upload(&project)
                .map(WorkResult::Review)
        });
    }

    fn start_transfer(&mut self, ctx: &egui::Context, plan: Option<Arc<CvatUploadPlan>>) {
        let Some((root, project)) = self.project.clone() else {
            return;
        };
        let server = self.server.clone();
        let token = self.token.clone();
        self.result = None;
        self.start_worker(ctx, move || {
            let workspace = Workspace::open(&root)?;
            let client = CvatClient::connect(&server, &token)?;
            let (connection, upload) = client.transfer(&workspace, &project, plan.as_deref())?;
            let jobs = if upload.status == "finished" {
                job_links(&client, upload.task_id)?
            } else {
                Vec::new()
            };
            Ok(WorkResult::Checked(CheckedTask {
                connection,
                task_id: Some(upload.task_id),
                upload: Some(upload),
                jobs,
            }))
        });
    }

    fn handle_field_changes(&mut self, server_changed: bool, other_changed: bool) {
        if server_changed {
            self.token.zeroize();
        }
        if server_changed || other_changed {
            self.result = None;
            self.review = None;
            self.error = None;
            self.credential_notice = None;
        }
    }

    fn start_credential(&mut self, ctx: &egui::Context, action: CredentialAction) {
        let server = self.server.clone();
        self.credential_notice = None;
        self.start_worker(ctx, move || {
            cvat_credentials::execute(&server, action).map(WorkResult::Credential)
        });
    }

    fn apply_credential(&mut self, result: CredentialResult) {
        self.credential_notice = Some(match result {
            CredentialResult::Saved => "Token saved in the OS credential store for this server.",
            CredentialResult::Loaded(token) => {
                self.token = token;
                self.result = None;
                self.review = None;
                "Saved token loaded for this server."
            }
            CredentialResult::Forgotten => {
                self.token.zeroize();
                self.result = None;
                self.review = None;
                "Saved token removed for this server."
            }
        });
    }

    fn start_worker(
        &mut self,
        ctx: &egui::Context,
        operation: impl FnOnce() -> vision_studio_engine::Result<WorkResult> + Send + 'static,
    ) {
        self.error = None;
        let ctx = ctx.clone();
        let (send, receive) = mpsc::channel();
        let worker = std::thread::Builder::new()
            .name("cvat-work".into())
            .spawn(move || {
                let _ = send.send(operation());
                ctx.request_repaint();
            });
        match worker {
            Ok(_) => self.pending = Some(receive),
            Err(_) => self.error = Some("Could not start the CVAT operation.".into()),
        }
    }

    fn poll(&mut self) {
        let Some(receiver) = &self.pending else {
            return;
        };
        match receiver.try_recv() {
            Ok(Ok(WorkResult::Checked(result))) => self.result = Some(result),
            Ok(Ok(WorkResult::Credential(result))) => self.apply_credential(result),
            Ok(Ok(WorkResult::Review(plan))) => {
                self.review = Some(Arc::new(plan));
                self.focus_review = true;
            }
            Ok(Err(error)) => self.error = Some(error.to_string()),
            Err(TryRecvError::Disconnected) => {
                self.error = Some("The CVAT connection check stopped.".into())
            }
            Err(TryRecvError::Empty) => return,
        }
        self.pending = None;
    }
}

fn field(
    ui: &mut egui::Ui,
    title: &str,
    value: &mut String,
    id: Id,
    secret: bool,
) -> egui::Response {
    let label = ui.label(title);
    let response = ui
        .add(
            egui::TextEdit::singleline(value)
                .id(id)
                .password(secret)
                .desired_width(f32::INFINITY),
        )
        .labelled_by(label.id);
    // Password masking hides the display and disables copying, but egui still tracks undo history.
    if secret {
        if let Some(mut state) = egui::TextEdit::load_state(ui.ctx(), id) {
            state.clear_undoer();
            egui::TextEdit::store_state(ui.ctx(), id, state);
        }
    }
    response
}

fn task_id(value: &str) -> Result<Option<u64>, &'static str> {
    let value = value.trim();
    if value.is_empty() {
        return Ok(None);
    }
    value
        .parse::<u64>()
        .ok()
        .filter(|id| *id > 0)
        .map(Some)
        .ok_or("Enter a positive CVAT task ID, or leave it blank to check the connection.")
}

fn check_task(
    server: &str,
    token: &str,
    task_id: Option<u64>,
) -> vision_studio_engine::Result<CheckedTask> {
    let client = CvatClient::connect(server, token)?;
    let connection = client.check()?;
    let jobs = task_id
        .map(|id| job_links(&client, id))
        .transpose()?
        .unwrap_or_default();
    Ok(CheckedTask {
        connection,
        task_id,
        jobs,
        upload: None,
    })
}

fn job_links(
    client: &CvatClient,
    task_id: u64,
) -> vision_studio_engine::Result<Vec<(CvatJob, String)>> {
    client
        .jobs_for_task(task_id)?
        .into_iter()
        .map(|job| {
            let url = client.job_url(&job)?;
            Ok((job, url))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_verified_job_opens_in_the_browser_with_the_keyboard() {
        use eframe::egui::{Event, Key, Modifiers, OutputCommand};
        use vision_studio_engine::cvat::CvatAccount;

        let ctx = egui::Context::default();
        let url = "http://localhost:8080/tasks/4/jobs/17";
        let (send, pending) = mpsc::channel();
        let mut dialog = CvatDialog {
            pending: Some(pending),
            ..CvatDialog::default()
        };
        send.send(Ok(WorkResult::Checked(CheckedTask {
            connection: CvatConnection {
                version: "2.82.0".into(),
                account: CvatAccount {
                    id: 2,
                    username: "reviewer".into(),
                },
            },
            task_id: Some(4),
            upload: None,
            jobs: vec![(
                CvatJob {
                    id: 17,
                    task_id: 4,
                    stage: "annotation".into(),
                    state: "new".into(),
                },
                url.into(),
            )],
        })))
        .unwrap();

        let mut frame = |key: Option<Key>| {
            let events = key
                .into_iter()
                .flat_map(|key| {
                    [true, false].map(|pressed| Event::Key {
                        key,
                        physical_key: None,
                        pressed,
                        repeat: false,
                        modifiers: Modifiers::NONE,
                    })
                })
                .collect();
            ctx.run(
                egui::RawInput {
                    screen_rect: Some(egui::Rect::from_min_size(
                        egui::Pos2::ZERO,
                        egui::vec2(1024.0, 768.0),
                    )),
                    events,
                    ..Default::default()
                },
                |ctx| {
                    dialog.show(ctx, false);
                },
            )
        };
        let _ = frame(None::<Key>);
        let _ = frame(None);
        for _ in 0..4 {
            let _ = frame(Some(Key::Tab));
        }
        let output = frame(Some(Key::Enter));
        assert!(output
            .platform_output
            .commands
            .into_iter()
            .any(|command| { matches!(command, OutputCommand::OpenUrl(link) if link.url == url) }));
    }

    #[test]
    fn reviews_upload_before_the_keyboard_can_submit_it() -> vision_studio_engine::Result<()> {
        use eframe::egui::{Event, Key, Modifiers};
        use vision_studio_engine::{create_workspace, ProjectTemplate};

        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        create_workspace(&root)?;
        let workspace = Workspace::open(&root)?;
        let project = workspace.create_project("Vehicles", ProjectTemplate::Detection, &["Car"])?;
        std::fs::write(root.join("storage/a.png"), b"\x89PNG\r\n\x1a\nfixture")?;
        let db = rusqlite::Connection::open(root.join("vision_studio.db"))?;
        db.execute(
            "INSERT INTO media_assets VALUES
            ('a',?1,'a.png','storage/a.png','image/png',1,1,'unannotated',CURRENT_TIMESTAMP)",
            [&project],
        )?;
        let ctx = egui::Context::default();
        let mut dialog = CvatDialog::for_project(Some((root, project)));
        let frame = |dialog: &mut CvatDialog, key: Option<Key>| {
            let events = key
                .into_iter()
                .flat_map(|key| {
                    [true, false].map(|pressed| Event::Key {
                        key,
                        physical_key: None,
                        pressed,
                        repeat: false,
                        modifiers: Modifiers::NONE,
                    })
                })
                .collect();
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(egui::Rect::from_min_size(
                        egui::Pos2::ZERO,
                        egui::vec2(1024.0, 768.0),
                    )),
                    events,
                    ..Default::default()
                },
                |ctx| {
                    dialog.show(ctx, false);
                },
            );
        };
        let wait = |dialog: &mut CvatDialog| {
            let deadline = std::time::Instant::now() + std::time::Duration::from_secs(5);
            loop {
                frame(dialog, None);
                if dialog.pending.is_none() {
                    break;
                }
                assert!(std::time::Instant::now() < deadline);
                std::thread::sleep(std::time::Duration::from_millis(5));
            }
        };
        frame(&mut dialog, None);
        frame(&mut dialog, None);
        for _ in 0..4 {
            frame(&mut dialog, Some(Key::Tab));
        }
        frame(&mut dialog, Some(Key::Enter));
        wait(&mut dialog);
        let review = dialog.review.as_ref().expect("reviewed batch");
        assert_eq!(review.image_count(), 1);
        assert_eq!(review.labels().collect::<Vec<_>>(), ["Car"]);
        assert!(dialog.error.is_none());
        assert!(dialog.result.is_none());
        for _ in 0..2 {
            frame(&mut dialog, Some(Key::Tab));
        }
        frame(&mut dialog, Some(Key::Enter));
        wait(&mut dialog);
        assert!(dialog
            .error
            .as_ref()
            .is_some_and(|error| error.contains("personal access token")));
        Ok(())
    }

    #[test]
    fn password_editor_discards_token_undo_history() {
        let ctx = egui::Context::default();
        let id = Id::new("secret_history_fixture");
        let mut token = String::new();
        let _ = ctx.run(egui::RawInput::default(), |ctx| {
            egui::CentralPanel::default().show(ctx, |ui| {
                ui.memory_mut(|memory| memory.request_focus(id));
                field(ui, "Token", &mut token, id, true);
            });
        });
        let _ = ctx.run(
            egui::RawInput {
                events: vec![egui::Event::Text("fixture-token".into())],
                ..Default::default()
            },
            |ctx| {
                egui::CentralPanel::default().show(ctx, |ui| {
                    field(ui, "Token", &mut token, id, true);
                });
            },
        );
        assert_eq!(token, "fixture-token");
        let state = egui::TextEdit::load_state(&ctx, id).unwrap();
        assert!(!state
            .undoer()
            .has_undo(&(Default::default(), String::new())));
    }

    #[test]
    fn changing_the_server_or_forgetting_a_token_clears_it_from_the_form() {
        let mut dialog = CvatDialog::default();
        dialog.apply_credential(CredentialResult::Loaded(Zeroizing::new(
            "fixture-token".into(),
        )));
        dialog.handle_field_changes(false, true);
        assert_eq!(dialog.token.as_str(), "fixture-token");
        dialog.handle_field_changes(true, false);
        assert!(dialog.token.is_empty());
        dialog.apply_credential(CredentialResult::Loaded(Zeroizing::new(
            "another-fixture".into(),
        )));
        dialog.apply_credential(CredentialResult::Forgotten);
        assert!(dialog.token.is_empty());
        assert_eq!(
            dialog.credential_notice,
            Some("Saved token removed for this server.")
        );
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "requires a disposable and unlocked Secret Service session"]
    fn keyboard_can_save_load_and_forget_in_disposable_secret_service(
    ) -> vision_studio_engine::Result<()> {
        use eframe::egui::{Event, Key, Modifiers};
        if std::env::var_os("VISIONSTUDIO_TEST_ISOLATED_KEYRING").is_none() {
            return Err("Run this test in a disposable Secret Service session.".into());
        }
        let fixture = tempfile::tempdir()?;
        let suffix = fixture
            .path()
            .file_name()
            .unwrap()
            .to_string_lossy()
            .replace('.', "");
        let server = format!("https://{suffix}.example.test/cvat");
        let use_button = |dialog: &mut CvatDialog, tabs: usize| {
            dialog.focus_server = true;
            let ctx = egui::Context::default();
            let frame = |dialog: &mut CvatDialog, key: Option<Key>| {
                let events = key
                    .into_iter()
                    .flat_map(|key| {
                        [true, false].map(|pressed| Event::Key {
                            key,
                            physical_key: None,
                            pressed,
                            repeat: false,
                            modifiers: Modifiers::NONE,
                        })
                    })
                    .collect();
                let _ = ctx.run(
                    egui::RawInput {
                        screen_rect: Some(egui::Rect::from_min_size(
                            egui::Pos2::ZERO,
                            egui::vec2(1024.0, 768.0),
                        )),
                        events,
                        ..Default::default()
                    },
                    |ctx| {
                        dialog.show(ctx, false);
                    },
                );
            };
            frame(dialog, None);
            frame(dialog, None);
            for _ in 0..tabs {
                frame(dialog, Some(Key::Tab));
            }
            frame(dialog, Some(Key::Enter));
            let deadline = std::time::Instant::now() + std::time::Duration::from_secs(10);
            while dialog.pending.is_some() {
                assert!(std::time::Instant::now() < deadline);
                std::thread::sleep(std::time::Duration::from_millis(5));
                frame(dialog, None);
            }
        };
        let mut save = CvatDialog {
            server: server.clone(),
            token: Zeroizing::new("fixture-token".into()),
            ..CvatDialog::default()
        };
        use_button(&mut save, 5);
        assert_eq!(
            save.credential_notice,
            Some("Token saved in the OS credential store for this server."),
            "{:?}",
            save.error
        );
        let mut load = CvatDialog {
            server: format!("{server}/"),
            ..CvatDialog::default()
        };
        use_button(&mut load, 4);
        assert_eq!(load.token.as_str(), "fixture-token");
        use_button(&mut load, 6);
        assert!(load.token.is_empty());
        assert_eq!(
            load.credential_notice,
            Some("Saved token removed for this server."),
            "{:?}",
            load.error
        );
        use_button(&mut load, 4);
        assert!(load
            .error
            .as_ref()
            .is_some_and(|error| error.contains("No token")));
        Ok(())
    }

    #[test]
    fn task_id_is_optional_and_positive() {
        assert_eq!(task_id(" "), Ok(None));
        assert_eq!(task_id(" 42 "), Ok(Some(42)));
        for value in ["0", "-1", "task", "18446744073709551616"] {
            assert!(task_id(value).is_err());
        }
    }
}
