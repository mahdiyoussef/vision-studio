use eframe::egui::{self, Id};

use crate::media_dialog::MediaDialog;
use vision_studio_engine::{ClassChange, ProjectClass, ProjectTemplate, Workspace};

pub enum Outcome {
    Open,
    Cancel,
    Created(String),
    LabelsChanged,
    MediaChanged(String),
}

pub struct ProjectDialog {
    form: Form,
    error: Option<String>,
    focus_name: bool,
}

enum Form {
    Create {
        name: String,
        template: ProjectTemplate,
        labels: String,
    },
    Map(LabelMapping),
    Import(MediaDialog),
    Rename {
        project_id: String,
        classes: Vec<ProjectClass>,
        selection: Option<(usize, String)>,
    },
}

impl ProjectDialog {
    pub fn create() -> Self {
        let template = ProjectTemplate::default();
        Self {
            form: Form::Create {
                name: String::new(),
                template,
                labels: template.sample_labels().join("\n"),
            },
            error: None,
            focus_name: true,
        }
    }

    pub fn rename(project_id: String, classes: Vec<ProjectClass>) -> Self {
        Self {
            form: Form::Rename {
                project_id,
                classes,
                selection: None,
            },
            error: None,
            focus_name: true,
        }
    }

    pub fn map_labels(project_id: String, classes: Vec<ProjectClass>) -> Self {
        Self {
            form: Form::Map(LabelMapping {
                project_id,
                classes,
                step: MappingStep::Source,
            }),
            error: None,
            focus_name: true,
        }
    }

    pub fn import_media(project_id: String) -> Self {
        Self {
            form: Form::Import(MediaDialog::new(project_id)),
            error: None,
            focus_name: false,
        }
    }

    #[cfg(test)]
    pub fn import_ready_for_test(&self) -> bool {
        matches!(&self.form, Form::Import(dialog) if dialog.ready_for_test())
    }

    pub fn show(
        &mut self,
        ctx: &egui::Context,
        workspace: &Workspace,
        ime_active: bool,
    ) -> Outcome {
        let response = egui::Modal::new(Id::new(crate::commands::COMMAND_MODAL)).show(ctx, |ui| {
            ui.set_width(390.0);
            let interactive = !ui.is_sizing_pass();
            let result = match &mut self.form {
                Form::Create {
                    name,
                    template,
                    labels,
                } => {
                    ui.heading("New project");
                    text_field(ui, "Project name", name, &mut self.focus_name);
                    ui.label("Choose a template");
                    let previous = *template;
                    for option in ProjectTemplate::ALL {
                        ui.radio_value(template, option, option.title());
                    }
                    if *template != previous && labels == &previous.sample_labels().join("\n") {
                        *labels = template.sample_labels().join("\n");
                    }
                    ui.label(template.hint());
                    let label = ui.label("Labels (one per line)");
                    ui.add(
                        egui::TextEdit::multiline(labels)
                            .desired_rows(3)
                            .desired_width(f32::INFINITY),
                    )
                    .labelled_by(label.id);
                    if ui.button("Create project").clicked() && interactive && !ime_active {
                        let labels: Vec<_> = labels
                            .lines()
                            .map(str::trim)
                            .filter(|line| !line.is_empty())
                            .collect();
                        Some(
                            workspace
                                .create_project(name, *template, &labels)
                                .map(Outcome::Created),
                        )
                    } else {
                        None
                    }
                }
                Form::Import(dialog) => return dialog.show(ui, workspace, ime_active),
                Form::Map(mapping) => mapping.show(
                    ui,
                    workspace,
                    &mut self.error,
                    &mut self.focus_name,
                    ime_active,
                ),
                Form::Rename {
                    project_id,
                    classes,
                    selection,
                } => {
                    ui.heading("Rename project labels");
                    if let Some((index, name)) = selection {
                        let class = &classes[*index];
                        ui.label(format!("Current name: {}", class.name));
                        text_field(ui, "New label name", name, &mut self.focus_name);
                        if ui.button("Save label name").clicked() && interactive && !ime_active {
                            Some(
                                workspace
                                    .rename_class(project_id, &class.id, name)
                                    .map(|()| Outcome::LabelsChanged),
                            )
                        } else {
                            None
                        }
                    } else {
                        ui.label(
                            "Choose a label. Existing annotations stay linked after the rename.",
                        );
                        if classes.is_empty() {
                            ui.label("This project has no labels.");
                        }
                        egui::ScrollArea::vertical()
                            .max_height(320.0)
                            .show(ui, |ui| {
                                for (index, class) in classes.iter().enumerate() {
                                    let button = ui.button(format!("Rename {}", class.name));
                                    if index == 0
                                        && interactive
                                        && std::mem::take(&mut self.focus_name)
                                    {
                                        button.request_focus();
                                    }
                                    if button.clicked() {
                                        *selection = Some((index, class.name.clone()));
                                        self.focus_name = true;
                                        ctx.request_repaint();
                                    }
                                }
                            });
                        None
                    }
                }
            };
            if let Some(result) = result {
                match result {
                    Ok(outcome) => return outcome,
                    Err(error) => self.error = Some(error.to_string()),
                }
            }
            let cancel = ui.button("Cancel");
            if let Some(error) = &self.error {
                ui.label(error);
            }
            if cancel.clicked() {
                Outcome::Cancel
            } else {
                Outcome::Open
            }
        });
        if matches!(response.inner, Outcome::Open) && !ime_active && response.should_close() {
            match &self.form {
                Form::Import(dialog) => dialog.cancel_or_close(),
                _ => Outcome::Cancel,
            }
        } else {
            response.inner
        }
    }
}

fn text_field(ui: &mut egui::Ui, label: &str, value: &mut String, focus: &mut bool) {
    let field_id = Id::new(("project_form", label));
    let label = ui.label(label);
    if !ui.is_sizing_pass() && std::mem::take(focus) {
        ui.memory_mut(|memory| memory.request_focus(field_id));
    }
    ui.add(
        egui::TextEdit::singleline(value)
            .id(field_id)
            .desired_width(f32::INFINITY),
    )
    .labelled_by(label.id);
}

struct LabelMapping {
    project_id: String,
    classes: Vec<ProjectClass>,
    step: MappingStep,
}

enum MappingStep {
    Source,
    Target(usize),
    Confirm(usize, ClassChange),
}

impl LabelMapping {
    fn show(
        &mut self,
        ui: &mut egui::Ui,
        workspace: &Workspace,
        error: &mut Option<String>,
        focus: &mut bool,
        ime_active: bool,
    ) -> Option<vision_studio_engine::Result<Outcome>> {
        let interactive = !ui.is_sizing_pass() && !ime_active;
        ui.heading("Merge or retire project labels");
        let next = match &self.step {
            MappingStep::Source => {
                ui.label("Choose the label to replace or retire.");
                if self.classes.is_empty() {
                    ui.label("This project has no active labels.");
                }
                let mut selected = None;
                egui::ScrollArea::vertical()
                    .max_height(320.0)
                    .show(ui, |ui| {
                        for (index, class) in self.classes.iter().enumerate() {
                            let button = ui.button(format!("Choose {}", class.name));
                            if interactive && std::mem::take(focus) {
                                button.request_focus();
                            }
                            if interactive && button.clicked() {
                                selected = Some(MappingStep::Target(index));
                            }
                        }
                    });
                selected
            }
            MappingStep::Target(index) => {
                let source = &self.classes[*index];
                ui.label(format!("Source label: {}", source.name));
                ui.label("Choose a replacement, or retire this label if it has no annotations.");
                let back = ui.button("Back to source labels");
                if interactive && std::mem::take(focus) {
                    back.request_focus();
                }
                if interactive && back.clicked() {
                    Some(MappingStep::Source)
                } else {
                    let mut choice = None;
                    egui::ScrollArea::vertical()
                        .max_height(270.0)
                        .show(ui, |ui| {
                            for class in self.classes.iter().filter(|class| class.id != source.id) {
                                if interactive_button(
                                    ui,
                                    format!("Replace with {}", class.name),
                                    interactive,
                                ) {
                                    choice = Some(Some(class.id.as_str()));
                                }
                            }
                        });
                    if interactive_button(ui, "Retire without replacement", interactive) {
                        choice = Some(None);
                    }
                    choice.and_then(|target| {
                        match workspace.plan_class_change(&self.project_id, &source.id, target) {
                            Ok(plan) => Some(MappingStep::Confirm(*index, plan)),
                            Err(problem) => {
                                *error = Some(problem.to_string());
                                None
                            }
                        }
                    })
                }
            }
            MappingStep::Confirm(index, plan) => {
                let title = if let Some(target) = plan.target() {
                    ui.label(format!(
                        "Merge {} into {}.",
                        plan.source().name,
                        target.name
                    ));
                    ui.label(format!("Annotations to move: {}.", plan.annotation_count()));
                    "Confirm merge"
                } else {
                    ui.label(format!(
                        "Retire {} without a replacement.",
                        plan.source().name
                    ));
                    ui.label("This label has no annotations.");
                    "Confirm retirement"
                };
                let back = ui.button("Back to replacement choices");
                if interactive && std::mem::take(focus) {
                    back.request_focus();
                }
                if interactive && back.clicked() {
                    Some(MappingStep::Target(*index))
                } else {
                    if interactive_button(ui, title, interactive) {
                        return Some(
                            workspace
                                .apply_class_change(plan)
                                .map(|()| Outcome::LabelsChanged),
                        );
                    }
                    None
                }
            }
        };
        if let Some(next) = next {
            self.step = next;
            *focus = true;
            *error = None;
            ui.ctx().request_repaint();
        }
        None
    }
}

fn interactive_button(
    ui: &mut egui::Ui,
    title: impl Into<egui::WidgetText>,
    interactive: bool,
) -> bool {
    ui.button(title).clicked() && interactive
}
