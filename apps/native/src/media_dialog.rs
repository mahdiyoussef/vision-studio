use std::path::PathBuf;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    mpsc::{self, Receiver, TryRecvError},
    Arc,
};
use std::thread;

use eframe::egui::{self, Id};
use vision_studio_engine::{
    prepare_media_import, ImportReport, ImportResult, MediaImportPlan, MediaScanOutcome, Workspace,
};

use crate::project_dialog::Outcome;

pub struct MediaDialog {
    project: String,
    source: String,
    plan: Option<Arc<MediaImportPlan>>,
    report: Option<ImportReport>,
    job: Option<Job>,
    error: Option<String>,
    needs_focus: bool,
    changed: bool,
}

enum JobResult {
    Scanned(vision_studio_engine::Result<MediaImportPlan>),
    Imported(vision_studio_engine::Result<ImportReport>),
}

struct Job {
    result: Receiver<JobResult>,
    cancel: Arc<AtomicBool>,
}

impl Drop for Job {
    fn drop(&mut self) {
        self.cancel.store(true, Ordering::Relaxed);
    }
}

impl MediaDialog {
    pub fn new(project: String) -> Self {
        Self {
            project,
            source: String::new(),
            plan: None,
            report: None,
            job: None,
            error: None,
            needs_focus: true,
            changed: false,
        }
    }

    #[cfg(test)]
    pub fn ready_for_test(&self) -> bool {
        self.plan.is_some() && self.job.is_none()
    }

    pub fn cancel_or_close(&self) -> Outcome {
        if let Some(job) = &self.job {
            job.cancel.store(true, Ordering::Relaxed);
            Outcome::Open
        } else if self.changed {
            Outcome::MediaChanged(self.project.clone())
        } else {
            Outcome::Cancel
        }
    }

    pub fn show(&mut self, ui: &mut egui::Ui, workspace: &Workspace, ime_active: bool) -> Outcome {
        let ctx = ui.ctx().clone();
        self.poll();
        ui.heading("Import project images");
        let interactive = !ui.is_sizing_pass() && !ime_active;
        if let Some(job) = &self.job {
            ui.spinner();
            let cancelling = job.cancel.load(Ordering::Relaxed);
            ui.label(if cancelling {
                "Stopping after the current file…"
            } else if self.plan.is_some() {
                "Importing images…"
            } else {
                "Scanning images…"
            });
            let cancel = ui.add_enabled(!cancelling, egui::Button::new("Cancel operation"));
            focus_button(&cancel, &mut self.needs_focus, interactive);
            if interactive && cancel.clicked() {
                return self.cancel_or_close();
            }
            return Outcome::Open;
        }

        if let Some(plan) = &self.plan {
            let plan = Arc::clone(plan);
            let change = ui.button("Change source or scan again");
            focus_button(&change, &mut self.needs_focus, interactive);
            if interactive && change.clicked() {
                self.plan = None;
                self.report = None;
                self.error = None;
                self.needs_focus = true;
                ctx.request_repaint();
                return Outcome::Open;
            }
            let ready = plan
                .scan()
                .entries
                .iter()
                .filter(|entry| matches!(entry.outcome, MediaScanOutcome::Ready { .. }))
                .count();
            let title = if self.report.as_ref().is_some_and(|report| report.cancelled) {
                "Resume import"
            } else if self.report.is_some() {
                "Retry import"
            } else {
                "Import ready images"
            };
            if ui
                .add_enabled(ready != 0, egui::Button::new(title))
                .clicked()
                && interactive
            {
                let root = workspace.root().to_path_buf();
                let project = self.project.clone();
                self.start(&ctx, move |cancel| {
                    JobResult::Imported(Workspace::open(&root).and_then(|workspace| {
                        workspace.import_media(&project, &plan, || cancel.load(Ordering::Relaxed))
                    }))
                });
                return Outcome::Open;
            }
            let close = ui.button("Close");
            if let Some(report) = &self.report {
                show_report(ui, report, plan.scan().entries.len());
            } else {
                ui.label(format!(
                    "{ready} ready · {} skipped or failed",
                    plan.scan().entries.len() - ready
                ));
                show_entries(ui, &plan.scan().entries, |entry| {
                    let status = match &entry.outcome {
                        MediaScanOutcome::Ready { .. } => "Ready",
                        MediaScanOutcome::Skipped { reason } => reason,
                        MediaScanOutcome::Error { detail } => detail,
                    };
                    format!("{} · {status}", entry.relative_path)
                });
            }
            if interactive && close.clicked() {
                return self.cancel_or_close();
            }
        } else {
            let id = Id::new("media_import_source");
            if interactive && std::mem::take(&mut self.needs_focus) {
                ui.memory_mut(|memory| memory.request_focus(id));
            }
            let label = ui.label("Image folder or ZIP archive");
            ui.add(
                egui::TextEdit::singleline(&mut self.source)
                    .id(id)
                    .desired_width(f32::INFINITY),
            )
            .labelled_by(label.id);
            if ui.button("Scan source").clicked() && interactive {
                if self.source.trim().is_empty() {
                    self.error = Some("Enter an image folder or ZIP archive.".into());
                } else {
                    let source = PathBuf::from(self.source.trim());
                    self.start(&ctx, move |cancel| {
                        JobResult::Scanned(prepare_media_import(&source, || {
                            cancel.load(Ordering::Relaxed)
                        }))
                    });
                }
            }
            if ui.button("Close").clicked() && interactive {
                return self.cancel_or_close();
            }
        }

        if let Some(error) = &self.error {
            ui.label(error);
        }
        Outcome::Open
    }

    fn poll(&mut self) {
        let Some(job) = &self.job else { return };
        let result = match job.result.try_recv() {
            Ok(result) => Some(result),
            Err(TryRecvError::Empty) => return,
            Err(TryRecvError::Disconnected) => None,
        };
        self.job = None;
        self.needs_focus = true;
        match result {
            Some(JobResult::Scanned(Ok(plan))) => self.plan = Some(Arc::new(plan)),
            Some(JobResult::Imported(Ok(report))) => {
                self.changed |= report
                    .entries
                    .iter()
                    .any(|entry| matches!(entry, ImportResult::Imported { .. }));
                self.report = Some(report);
            }
            Some(JobResult::Scanned(Err(error))) | Some(JobResult::Imported(Err(error))) => {
                self.error = Some(error.to_string());
            }
            None => {
                self.error =
                    Some("The media worker stopped. Scan the source again to resume.".into())
            }
        }
    }

    fn start(
        &mut self,
        ctx: &egui::Context,
        operation: impl FnOnce(&AtomicBool) -> JobResult + Send + 'static,
    ) {
        self.error = None;
        self.needs_focus = true;
        let cancel = Arc::new(AtomicBool::new(false));
        let worker_cancel = Arc::clone(&cancel);
        let (send, result) = mpsc::channel();
        let ctx = ctx.clone();
        thread::spawn(move || {
            let _ = send.send(operation(&worker_cancel));
            ctx.request_repaint();
        });
        self.job = Some(Job { result, cancel });
    }
}

fn focus_button(response: &egui::Response, needs_focus: &mut bool, interactive: bool) {
    if interactive && std::mem::take(needs_focus) {
        response.request_focus();
    }
}

fn show_report(ui: &mut egui::Ui, report: &ImportReport, planned: usize) {
    let mut added = 0;
    let mut existing = 0;
    let mut skipped = 0;
    let mut failed = 0;
    for entry in &report.entries {
        match entry {
            ImportResult::Imported { .. } => added += 1,
            ImportResult::AlreadyPresent { .. } => existing += 1,
            ImportResult::Skipped { .. } => skipped += 1,
            ImportResult::Error { .. } => failed += 1,
        }
    }
    ui.label(format!(
        "{added} imported · {existing} already present · {skipped} skipped · {failed} failed"
    ));
    if report.cancelled {
        ui.label(format!(
            "Import cancelled. {} entries remain to review.",
            planned - report.entries.len()
        ));
    }
    show_entries(ui, &report.entries, |entry| match entry {
        ImportResult::Imported { relative_path, .. } => format!("{relative_path} · Imported"),
        ImportResult::AlreadyPresent { relative_path, .. } => {
            format!("{relative_path} · Already present")
        }
        ImportResult::Skipped {
            relative_path,
            reason,
        } => format!("{relative_path} · {reason}"),
        ImportResult::Error {
            relative_path,
            detail,
        } => format!("{relative_path} · {detail}"),
    });
}

fn show_entries<T>(ui: &mut egui::Ui, entries: &[T], describe: impl Fn(&T) -> String) {
    egui::ScrollArea::vertical().max_height(260.0).show_rows(
        ui,
        ui.text_style_height(&egui::TextStyle::Body),
        entries.len(),
        |ui, rows| {
            for entry in &entries[rows] {
                ui.add(egui::Label::new(describe(entry)).truncate());
            }
        },
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cancellation_waits_for_the_worker_and_keeps_completed_imports_visible() {
        let mut dialog = MediaDialog::new("project".into());
        let cancel = Arc::new(AtomicBool::new(false));
        let (send, result) = mpsc::channel();
        dialog.job = Some(Job {
            result,
            cancel: Arc::clone(&cancel),
        });

        assert!(matches!(dialog.cancel_or_close(), Outcome::Open));
        assert!(cancel.load(Ordering::Relaxed));
        dialog.poll();
        assert!(matches!(dialog.cancel_or_close(), Outcome::Open));
        send.send(JobResult::Imported(Ok(ImportReport {
            entries: vec![ImportResult::Imported {
                relative_path: "a.png".into(),
                id: "asset".into(),
            }],
            cancelled: true,
        })))
        .unwrap();
        dialog.poll();
        assert!(dialog.report.as_ref().unwrap().cancelled);
        assert!(matches!(dialog.cancel_or_close(), Outcome::MediaChanged(id) if id == "project"));
    }
}
