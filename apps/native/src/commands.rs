use eframe::egui::{self, Event, Id, ImeEvent, Key, KeyboardShortcut, Modifiers};

use crate::shortcuts::ShortcutProfile;

#[derive(
    Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, serde::Deserialize, serde::Serialize,
)]
#[serde(rename_all = "snake_case")]
pub enum Action {
    OpenPalette,
    OpenWorkspace,
    FindImages,
    PreviousProject,
    NextProject,
    PreviousImage,
    NextImage,
    ToggleAnnotations,
    EditShortcuts,
    CreateProject,
    RenameLabels,
    MergeOrRetireLabels,
    ImportMedia,
    ConnectCvat,
    PythonJobCenter,
    SelectAnnotationTool,
    BoxAnnotationTool,
    PolygonAnnotationTool,
    DeleteAnnotation,
    SaveAnnotations,
}

impl Action {
    pub fn focus_target(self) -> Option<Id> {
        match self {
            Self::OpenWorkspace => Some(Id::new("workspace_path")),
            Self::FindImages => Some(Id::new("image_filter")),
            _ => None,
        }
    }
}

#[derive(Clone, Copy)]
pub struct Command {
    pub action: Action,
    pub title: &'static str,
    pub shortcut: Option<KeyboardShortcut>,
    pub navigation: bool,
}

pub const COMMAND_MODAL: &str = "command_palette";

pub const COMMANDS: &[Command] = &[
    Command {
        action: Action::OpenPalette,
        title: "Command palette",
        shortcut: Some(KeyboardShortcut::new(Modifiers::COMMAND, Key::K)),
        navigation: false,
    },
    Command {
        action: Action::OpenWorkspace,
        title: "Open workspace folder",
        shortcut: Some(KeyboardShortcut::new(Modifiers::COMMAND, Key::O)),
        navigation: false,
    },
    Command {
        action: Action::FindImages,
        title: "Find images by filename",
        shortcut: Some(KeyboardShortcut::new(Modifiers::COMMAND, Key::F)),
        navigation: false,
    },
    Command {
        action: Action::PreviousProject,
        title: "Previous project",
        shortcut: Some(KeyboardShortcut::new(Modifiers::ALT, Key::ArrowLeft)),
        navigation: true,
    },
    Command {
        action: Action::NextProject,
        title: "Next project",
        shortcut: Some(KeyboardShortcut::new(Modifiers::ALT, Key::ArrowRight)),
        navigation: true,
    },
    Command {
        action: Action::PreviousImage,
        title: "Previous image",
        shortcut: Some(KeyboardShortcut::new(Modifiers::ALT, Key::ArrowUp)),
        navigation: true,
    },
    Command {
        action: Action::NextImage,
        title: "Next image",
        shortcut: Some(KeyboardShortcut::new(Modifiers::ALT, Key::ArrowDown)),
        navigation: true,
    },
    Command {
        action: Action::ToggleAnnotations,
        title: "Toggle annotation outlines",
        shortcut: None,
        navigation: false,
    },
    Command {
        action: Action::CreateProject,
        title: "New project",
        shortcut: None,
        navigation: false,
    },
    Command {
        action: Action::RenameLabels,
        title: "Rename project labels",
        shortcut: None,
        navigation: false,
    },
    Command {
        action: Action::MergeOrRetireLabels,
        title: "Merge or retire project labels",
        shortcut: None,
        navigation: false,
    },
    Command {
        action: Action::ImportMedia,
        title: "Import project images",
        shortcut: None,
        navigation: false,
    },
    Command {
        action: Action::ConnectCvat,
        title: "Connect to CVAT Community",
        shortcut: None,
        navigation: false,
    },
    Command {
        action: Action::PythonJobCenter,
        title: "Python training jobs",
        shortcut: None,
        navigation: false,
    },
    Command {
        action: Action::SelectAnnotationTool,
        title: "Select annotation tool",
        shortcut: Some(KeyboardShortcut::new(Modifiers::NONE, Key::S)),
        navigation: false,
    },
    Command {
        action: Action::BoxAnnotationTool,
        title: "Box annotation tool",
        shortcut: Some(KeyboardShortcut::new(Modifiers::NONE, Key::B)),
        navigation: false,
    },
    Command {
        action: Action::PolygonAnnotationTool,
        title: "Polygon annotation tool",
        shortcut: Some(KeyboardShortcut::new(Modifiers::NONE, Key::P)),
        navigation: false,
    },
    Command {
        action: Action::DeleteAnnotation,
        title: "Delete selected annotation",
        shortcut: Some(KeyboardShortcut::new(Modifiers::NONE, Key::Delete)),
        navigation: false,
    },
    Command {
        action: Action::SaveAnnotations,
        title: "Save annotations",
        shortcut: Some(KeyboardShortcut::new(Modifiers::COMMAND, Key::S)),
        navigation: false,
    },
    Command {
        action: Action::EditShortcuts,
        title: "Keyboard shortcuts",
        shortcut: None,
        navigation: false,
    },
];

pub fn take_key(ctx: &egui::Context, shortcut: KeyboardShortcut, allow_repeat: bool) -> bool {
    ctx.input_mut(|input| {
        let matching = input.events.iter().position(|event| {
            matches!(event, Event::Key { key, modifiers, pressed: true, repeat, .. }
                if *key == shortcut.logical_key
                    && modifiers.matches_exact(shortcut.modifiers)
                    && (allow_repeat || !repeat))
        });
        if let Some(index) = matching {
            input.events.remove(index);
        }
        matching.is_some()
    })
}

pub fn observe_ime(ctx: &egui::Context, composing: &mut bool) -> bool {
    let mut block_shortcuts = *composing;
    ctx.input(|input| {
        for event in &input.events {
            match event {
                Event::Ime(ImeEvent::Preedit(text)) => {
                    *composing = !text.is_empty();
                    block_shortcuts = true;
                }
                Event::Ime(ImeEvent::Commit(_)) => {
                    *composing = false;
                    block_shortcuts = true;
                }
                Event::Ime(ImeEvent::Disabled) => *composing = false,
                _ => {}
            }
        }
    });
    block_shortcuts
}

pub struct Palette {
    query: String,
    selected: usize,
    return_focus: Option<Id>,
    needs_focus: bool,
    editor: Option<ShortcutEditor>,
}

pub enum Outcome {
    StayOpen,
    Dismiss,
    Run(Action),
}

impl Palette {
    pub fn open(ctx: &egui::Context) -> Self {
        Self {
            query: String::new(),
            selected: 0,
            return_focus: ctx.memory(|memory| memory.focused()),
            needs_focus: true,
            editor: None,
        }
    }

    pub fn open_editor(&mut self) {
        self.editor = Some(ShortcutEditor {
            needs_focus: true,
            ..ShortcutEditor::default()
        });
    }

    pub fn return_focus(self) -> Option<Id> {
        self.return_focus
    }

    pub fn show(
        &mut self,
        ctx: &egui::Context,
        available: &[Command],
        profile: &mut ShortcutProfile,
        ime_active: bool,
    ) -> Outcome {
        let field_id = Id::new("command_search");
        let response = egui::Modal::new(Id::new(COMMAND_MODAL)).show(ctx, |ui| {
            ui.set_width(400.0);
            if let Some(editor) = &mut self.editor {
                if editor.show(ui, profile, ime_active) {
                    self.editor = None;
                    self.needs_focus = true;
                    ctx.request_repaint();
                }
                return Outcome::StayOpen;
            }
            ui.heading("Command palette");
            let label = ui.label("Search commands");
            let interactive = !ui.is_sizing_pass();
            if interactive
                && (std::mem::take(&mut self.needs_focus)
                    || (ime_active
                        && ctx.memory(|memory| {
                            memory.focused().is_none() && memory.had_focus_last_frame(field_id)
                        })))
            {
                ctx.memory_mut(|memory| memory.request_focus(field_id));
            }
            let search_focused = ctx.memory(|memory| memory.has_focus(field_id));
            let (down, up, run) = if interactive && search_focused && !ime_active {
                (
                    take_key(
                        ctx,
                        KeyboardShortcut::new(Modifiers::NONE, Key::ArrowDown),
                        true,
                    ),
                    take_key(
                        ctx,
                        KeyboardShortcut::new(Modifiers::NONE, Key::ArrowUp),
                        true,
                    ),
                    take_key(
                        ctx,
                        KeyboardShortcut::new(Modifiers::NONE, Key::Enter),
                        false,
                    ),
                )
            } else {
                (false, false, false)
            };

            let field = ui
                .add(
                    egui::TextEdit::singleline(&mut self.query)
                        .id(field_id)
                        .return_key(None)
                        .desired_width(f32::INFINITY),
                )
                .labelled_by(label.id);
            if field.changed() {
                self.selected = 0;
            }

            let query = self.query.trim().to_lowercase();
            let matches: Vec<_> = available
                .iter()
                .filter(|entry| entry.title.to_lowercase().contains(&query))
                .collect();
            let last = matches.len().saturating_sub(1);
            self.selected = self
                .selected
                .saturating_add_signed(isize::from(down) - isize::from(up))
                .min(last);
            if matches.is_empty() {
                ui.label("No commands match your search.");
            }
            let mut action = None;
            for (index, entry) in matches.iter().enumerate() {
                let mut button = egui::Button::selectable(index == self.selected, entry.title);
                if let Some(shortcut) = profile.shortcut(entry) {
                    button = button.shortcut_text(ctx.format_shortcut(&shortcut));
                }
                if ui.add(button).clicked() {
                    action = Some(entry.action);
                }
            }
            if run {
                action = matches.get(self.selected).map(|entry| entry.action);
            }
            ui.label("Up and Down select · Enter runs · Esc closes");
            if action == Some(Action::EditShortcuts) {
                self.open_editor();
                ctx.request_repaint();
                Outcome::StayOpen
            } else if let Some(action) = action {
                Outcome::Run(action)
            } else if ui.button("Close").clicked() {
                Outcome::Dismiss
            } else {
                Outcome::StayOpen
            }
        });

        if !ime_active && response.should_close() {
            Outcome::Dismiss
        } else {
            response.inner
        }
    }
}

#[derive(Default)]
struct ShortcutEditor {
    capturing: Option<Command>,
    feedback: Option<String>,
    needs_focus: bool,
    focus_cancel: bool,
    profiles: Option<ProfileEditor>,
}

impl ShortcutEditor {
    fn show(&mut self, ui: &mut egui::Ui, profile: &mut ShortcutProfile, ime_active: bool) -> bool {
        let ctx = ui.ctx().clone();
        let interactive = !ui.is_sizing_pass();
        if interactive && !ime_active {
            if let Some(command) = self.capturing {
                if let Some((key, modifiers)) = capture_key(&ctx) {
                    if key == Key::Escape {
                        self.finish_capture();
                    } else {
                        match profile.rebind(command.action, key, modifiers) {
                            Ok(()) => self.finish_capture(),
                            Err(error) => self.feedback = Some(error),
                        }
                    }
                }
            }
        }

        ui.heading("Keyboard shortcuts");
        if let Some(notice) = &profile.notice {
            ui.label(notice);
        }
        if let Some(editor) = &mut self.profiles {
            if editor.show(ui, profile, ime_active) {
                self.profiles = None;
                self.needs_focus = true;
                ctx.request_repaint();
            }
            return false;
        }
        if let Some(command) = self.capturing {
            ui.label(format!(
                "Press a new shortcut for {}. Esc cancels.",
                command.title
            ));
            ui.label(
                "Use Ctrl/Cmd with a letter or number, or Alt with an arrow. Add Shift if needed.",
            );
            let cancel = ui.button("Cancel capture");
            if interactive && std::mem::take(&mut self.focus_cancel) {
                cancel.request_focus();
            }
            if cancel.clicked() {
                self.finish_capture();
            }
        } else {
            let back = ui.button("Back to commands");
            if interactive && std::mem::take(&mut self.needs_focus) {
                back.request_focus();
            }
            if back.clicked() {
                return true;
            }
            ui.label(format!("Active profile: {}", profile.active_name()));
            if ui.button("Manage profiles").clicked() {
                self.profiles = Some(ProfileEditor::default());
                self.feedback = None;
                ctx.request_repaint();
                return false;
            }
            egui::ScrollArea::vertical()
                .max_height(360.0)
                .show(ui, |ui| {
                    for command in COMMANDS {
                        let shortcut = profile
                            .shortcut(command)
                            .map(|shortcut| ctx.format_shortcut(&shortcut))
                            .unwrap_or_else(|| "Unassigned".into());
                        ui.horizontal_wrapped(|ui| {
                            if ui.button(format!("Change {}", command.title)).clicked() {
                                self.capturing = Some(*command);
                                self.focus_cancel = true;
                                self.feedback = None;
                                ctx.request_repaint();
                            }
                            ui.label(shortcut);
                            if profile.is_custom(command.action)
                                && ui.button(format!("Reset {}", command.title)).clicked()
                            {
                                self.feedback = profile.reset(command.action).err();
                            }
                        });
                    }
                });
            if profile.has_changes() && ui.button("Reset all shortcuts").clicked() {
                self.feedback = profile.reset_all().err();
            }
        }
        if let Some(feedback) = &self.feedback {
            ui.label(feedback);
        }
        false
    }

    fn finish_capture(&mut self) {
        self.capturing = None;
        self.feedback = None;
        self.needs_focus = true;
    }
}

struct ProfileEditor {
    name: String,
    feedback: Option<String>,
    needs_focus: bool,
}

impl Default for ProfileEditor {
    fn default() -> Self {
        Self {
            name: String::new(),
            feedback: None,
            needs_focus: true,
        }
    }
}

impl ProfileEditor {
    fn show(&mut self, ui: &mut egui::Ui, profile: &mut ShortcutProfile, ime_active: bool) -> bool {
        ui.heading("Shortcut profiles");
        ui.label(format!("Active profile: {}", profile.active_name()));
        let field_id = Id::new("new_shortcut_profile");
        if !ui.is_sizing_pass() && std::mem::take(&mut self.needs_focus) {
            ui.memory_mut(|memory| memory.request_focus(field_id));
        }
        let label = ui.label("New profile name");
        ui.add(egui::TextEdit::singleline(&mut self.name).id(field_id))
            .labelled_by(label.id);
        if ui.button("Create from defaults").clicked() && !ime_active {
            self.feedback = profile.create_profile(&self.name).err();
            if self.feedback.is_none() {
                self.name.clear();
            }
        }
        if ui.button("Back to shortcuts").clicked() {
            return true;
        }
        ui.separator();
        let names: Vec<_> = profile.names().map(str::to_owned).collect();
        egui::ScrollArea::vertical()
            .max_height(280.0)
            .show(ui, |ui| {
                for name in names {
                    let active = profile.active_name() == name;
                    if ui
                        .add_enabled(!active, egui::Button::new(format!("Use {name}")))
                        .clicked()
                        && !ime_active
                    {
                        self.feedback = profile.select_profile(&name).err();
                        if self.feedback.is_none() {
                            self.needs_focus = true;
                            ui.ctx().request_repaint();
                        }
                    }
                }
            });
        if let Some(error) = &self.feedback {
            ui.label(error);
        }
        false
    }
}

fn capture_key(ctx: &egui::Context) -> Option<(Key, Modifiers)> {
    ctx.input_mut(|input| {
        let index = input.events.iter().position(|event| {
            matches!(event, Event::Key { key, pressed: true, repeat: false, .. } if !matches!(key, Key::Tab | Key::Enter | Key::Space))
        })?;
        if let Event::Key { key, modifiers, .. } = input.events.remove(index) {
            Some((key, modifiers))
        } else {
            None
        }
    })
}
