mod commands;
mod cvat_credentials;
mod cvat_dialog;
mod cvat_sync_cli;
mod job_center;
mod media_dialog;
mod project_dialog;
mod shortcuts;

use std::ffi::{OsStr, OsString};
use std::ops::Range;
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver, Sender};
use std::thread;

use commands::{
    Action, Outcome, Palette, COMMANDS,
};
use cvat_dialog::CvatDialog;
use eframe::egui::{self, Color32, Key, Pos2, Rect, Stroke};
use job_center::JobCenterDialog;
use project_dialog::{Outcome as ProjectOutcome, ProjectDialog};
use shortcuts::ShortcutProfile;
use vision_studio_engine::{
    create_workspace, export_postgres, import_bundle, preflight_postgres, prepare_media_import,
    scan_media_folder, Media, Point, PreflightReport, Preview, Project, Shape, Workspace,
};

type PreviewResult = (u64, vision_studio_engine::Result<Preview>);
type PreviewRequest = (u64, PathBuf, Media);

fn main() -> vision_studio_engine::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let first = args.next();
    if let Some(flag @ ("--review-cvat-sync" | "--apply-cvat-sync" | "--export-cvat-revision")) =
        first.as_deref().and_then(OsStr::to_str)
    {
        return cvat_sync_cli::run(flag, args);
    }
    match first.as_deref().and_then(OsStr::to_str) {
        Some("--scan-media-folder") => {
            let folder = match (args.next(), args.next()) {
                (Some(folder), None) => PathBuf::from(folder),
                _ => return Err("Provide one folder to scan for images.".into()),
            };
            serde_json::to_writer_pretty(std::io::stdout().lock(), &scan_media_folder(&folder)?)?;
            println!();
            return Ok(());
        }
        Some("--scan-media") => {
            let folder = match (args.next(), args.next()) {
                (Some(folder), None) => PathBuf::from(folder),
                _ => return Err("Provide one folder or ZIP archive to scan.".into()),
            };
            let plan = prepare_media_import(&folder, || false)?;
            serde_json::to_writer_pretty(std::io::stdout().lock(), plan.scan())?;
            println!();
            return Ok(());
        }
        Some("--import-media") => {
            let (workspace, project, source) =
                match (args.next(), args.next(), args.next(), args.next()) {
                    (Some(workspace), Some(project), Some(source), None) => {
                        (PathBuf::from(workspace), project, PathBuf::from(source))
                    }
                    _ => {
                        return Err(
                            "Provide the Rust workspace, project ID, and a folder or ZIP archive."
                                .into(),
                        )
                    }
                };
            let project = project
                .to_str()
                .ok_or("The project ID must be valid UTF-8.")?;
            let workspace = Workspace::open(&workspace)?;
            let plan = prepare_media_import(&source, || false)?;
            let report = workspace.import_media(project, &plan, || false)?;
            serde_json::to_writer_pretty(std::io::stdout().lock(), &report)?;
            println!();
            return Ok(());
        }
        Some("--new-workspace") => {
            let destination = match (args.next(), args.next()) {
                (Some(destination), None) => PathBuf::from(destination),
                _ => return Err("Provide a single new workspace directory".into()),
            };
            create_workspace(&destination)?;
            println!("Created Rust workspace at {}", destination.display());
            return Ok(());
        }
        Some("--export-workspace") => {
            let (source, destination) = migration_paths(args)?;
            Workspace::open(&source)?.export_bundle(&destination)?;
            println!("Exported workspace bundle to {}", destination.display());
            return Ok(());
        }
        Some("--preflight-postgres") => {
            let source = match (args.next(), args.next()) {
                (Some(source), None) => PathBuf::from(source),
                _ => return Err("Provide the workspace folder that contains storage/".into()),
            };
            return print_preflight(preflight_postgres(&source)?);
        }
        Some("--export-postgres") => {
            let (source, destination) = migration_paths(args)?;
            export_postgres(&source, &destination)?;
            println!(
                "Exported PostgreSQL workspace bundle to {}",
                destination.display()
            );
            return Ok(());
        }
        Some("--import-workspace") => {
            let (source, destination) = migration_paths(args)?;
            import_bundle(&source, &destination)?;
            println!("Imported Rust workspace to {}", destination.display());
            return Ok(());
        }
        Some("--review-cvat-sync") | Some("--apply-cvat-sync") | Some("--export-cvat-revision") => {
            let flag = first
                .as_deref()
                .and_then(OsStr::to_str)
                .ok_or("Invalid CVAT sync flag.")?;
            cvat_sync_cli::run(flag, args)?;
            return Ok(());
        }
        _ => {}
    }
    let check = first.as_deref() == Some(OsStr::new("--check"));
    let preflight = first.as_deref() == Some(OsStr::new("--preflight"));
    let root = if check || preflight {
        args.next()
    } else {
        first
    }
    .map(PathBuf::from)
    .unwrap_or(std::env::current_dir()?);

    if check {
        let projects = Workspace::open(&root)?.projects()?;
        let image_count: u64 = projects.iter().map(|project| project.image_count).sum();
        println!("Projects: {} | Images: {image_count}", projects.len());
        return Ok(());
    }
    if preflight {
        return print_preflight(Workspace::open(&root)?.preflight()?);
    }

    eframe::run_native(
        "VisionStudio",
        eframe::NativeOptions {
            viewport: egui::ViewportBuilder::default().with_inner_size([1140.0, 760.0]),
            ..Default::default()
        },
        Box::new(move |context| {
            let mut studio = Studio::new(context.egui_ctx.clone(), root);
            studio.shortcuts = ShortcutProfile::load(shortcuts::config_path());
            Ok(Box::new(studio))
        }),
    )
    .map_err(|error| error.to_string())?;
    Ok(())
}

fn migration_paths(
    mut args: impl Iterator<Item = OsString>,
) -> vision_studio_engine::Result<(PathBuf, PathBuf)> {
    match (args.next(), args.next(), args.next()) {
        (Some(source), Some(destination), None) => Ok((source.into(), destination.into())),
        _ => Err("Provide a source directory and a new destination directory".into()),
    }
}

fn print_preflight(report: PreflightReport) -> vision_studio_engine::Result<()> {
    println!(
        "Projects: {} | Classes: {} | Assets: {} | Annotations: {}",
        report.projects, report.classes, report.media, report.annotations
    );
    println!("Issues: {}", report.issues.len());
    for issue in &report.issues {
        println!("{} {} — {}", issue.entity, issue.id, issue.detail);
    }
    if report.issues.is_empty() {
        return Ok(());
    }
    Err("Workspace preflight found issues".into())
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum AnnotationTool {
    Select,
    Box,
    Polygon,
}

impl Default for AnnotationTool {
    fn default() -> Self {
        Self::Select
    }
}

#[derive(Clone, Debug)]
struct EditableAnnotation {
    id: String,
    label: String,
    class_id: String,
    shape: Shape,
    model_generated: bool,
    saved: bool,
}

impl EditableAnnotation {
    fn center(&self, scale: f32, offset: Pos2, preview: &Preview) -> Pos2 {
        let to_screen = |point: Point| {
            Pos2::new(
                point.x / preview.source_size[0] * preview.size[0] as f32 * scale + offset.x,
                point.y / preview.source_size[1] * preview.size[1] as f32 * scale + offset.y,
            )
        };
        match &self.shape {
            Shape::Box { min, max } => {
                let c = Point {
                    x: (min.x + max.x) / 2.0,
                    y: (min.y + max.y) / 2.0,
                };
                to_screen(c)
            }
            Shape::Polygon(vertices) => {
                let cx = vertices.iter().map(|v| v.x).sum::<f32>() / vertices.len() as f32;
                let cy = vertices.iter().map(|v| v.y).sum::<f32>() / vertices.len() as f32;
                to_screen(Point { x: cx, y: cy })
            }
        }
    }
}

struct Studio {
    palette: Option<Palette>,
    shortcuts: ShortcutProfile,
    project_dialog: Option<ProjectDialog>,
    cvat_dialog: Option<CvatDialog>,
    job_center: Option<JobCenterDialog>,
    dialog_return_focus: Option<egui::Id>,
    projects_writable: bool,
    project_action_error: Option<String>,
    focus_after_palette: Option<egui::Id>,
    ime_composing: bool,
    workspace: Option<Workspace>,
    workspace_path: String,
    workspace_error: Option<String>,
    projects: Vec<Project>,
    project: Option<usize>,
    images: Vec<Media>,
    image: Option<usize>,
    image_filter: String,
    matching_images: Vec<usize>,
    visible_rows: Range<usize>,
    error: Option<String>,
    show_annotations: bool,
    preview: Option<(Preview, egui::TextureHandle)>,
    request_id: u64,
    preview_requests: Sender<PreviewRequest>,
    preview_results: Receiver<PreviewResult>,
    // Annotation editing state
    annotation_tool: AnnotationTool,
    annotations: Vec<EditableAnnotation>,
    selected_annotation: Option<String>,
    drawing_box: bool,
    box_start: Option<Pos2>,
    current_box: Option<egui::Rect>,
    polygon_points: Vec<Pos2>,
    annotations_dirty: bool,
    annotation_scale: f32,
    annotation_offset: Pos2,
}

impl Studio {
    fn new(ctx: egui::Context, root: PathBuf) -> Self {
        let (preview_requests, requests) = mpsc::channel();
        let (results, preview_results) = mpsc::channel();
        thread::spawn(move || load_previews(ctx, requests, results));
        let mut studio = Self {
            palette: None,
            shortcuts: ShortcutProfile::default(),
            project_dialog: None,
            cvat_dialog: None,
            job_center: None,
            dialog_return_focus: None,
            projects_writable: false,
            project_action_error: None,
            focus_after_palette: None,
            ime_composing: false,
            workspace: None,
            workspace_path: root.display().to_string(),
            workspace_error: None,
            projects: Vec::new(),
            project: None,
            images: Vec::new(),
            image: None,
            image_filter: String::new(),
            matching_images: Vec::new(),
            visible_rows: 0..0,
            error: None,
            show_annotations: true,
            preview: None,
            request_id: 0,
            preview_requests,
            preview_results,
            annotation_tool: AnnotationTool::Select,
            annotations: Vec::new(),
            selected_annotation: None,
            drawing_box: false,
            box_start: None,
            current_box: None,
            polygon_points: Vec::new(),
            annotations_dirty: false,
            annotation_scale: 1.0,
            annotation_offset: Pos2::ZERO,
        };
        studio.open_workspace(&root);
        studio
    }

    fn open_workspace(&mut self, root: &Path) {
        match Workspace::open(root).and_then(|workspace| Ok((workspace.projects()?, workspace))) {
            Ok((projects, workspace)) => {
                self.workspace_path = workspace.root().display().to_string();
                self.projects_writable = workspace.can_edit_projects().unwrap_or(false);
                self.project_action_error = None;
                self.workspace = Some(workspace);
                self.workspace_error = None;
                self.projects = projects;
                self.image_filter.clear();
                self.select_project((!self.projects.is_empty()).then_some(0));
            }
            Err(error) => {
                self.workspace_error = Some(format!("Could not open {}. {error}", root.display()));
            }
        }
    }

    fn select_project(&mut self, index: Option<usize>) {
        self.project = index;
        self.images.clear();
        self.select_image(None);
        self.visible_rows = 0..0;
        if let (Some(index), Some(workspace)) = (index, &self.workspace) {
            match workspace.images(&self.projects[index].id) {
                Ok(images) => self.images = images,
                Err(error) => self.error = Some(error.to_string()),
            }
        }
        self.filter_images();
    }

    fn filter_images(&mut self) {
        let query = self.image_filter.trim().to_lowercase();
        self.matching_images = self
            .images
            .iter()
            .enumerate()
            .filter(|(_, media)| query.is_empty() || media.filename.to_lowercase().contains(&query))
            .map(|(index, _)| index)
            .collect();
        if self
            .image
            .is_some_and(|index| self.matching_images.binary_search(&index).is_ok())
        {
            return;
        }
        let first = self.matching_images.first().copied();
        if first != self.image {
            self.select_image(first);
        }
    }

    fn select_image(&mut self, index: Option<usize>) {
        self.image = index;
        self.preview = None;
        self.error = None;
        self.request_id += 1;
        // Reset annotation editing state
        self.annotations.clear();
        self.selected_annotation = None;
        self.drawing_box = false;
        self.box_start = None;
        self.current_box = None;
        self.polygon_points.clear();
        self.annotations_dirty = false;
        self.annotation_scale = 1.0;
        self.annotation_offset = Pos2::ZERO;
        if let (Some(index), Some(workspace)) = (index, &self.workspace) {
            if self
                .preview_requests
                .send((
                    self.request_id,
                    workspace.root().to_path_buf(),
                    self.images[index].clone(),
                ))
                .is_err()
            {
                self.error = Some("The image preview worker stopped.".into());
            }
            // Load existing annotations synchronously for editing
            if let Ok(preview) = workspace.preview(&self.images[index]) {
                self.annotations = preview
                    .annotations
                    .into_iter()
                    .enumerate()
                    .map(|(i, ann)| EditableAnnotation {
                        id: format!("ann-{i}"),
                        label: ann.label,
                        class_id: String::new(),
                        shape: ann.shape,
                        model_generated: ann.model_generated,
                        saved: true,
                    })
                    .collect();
            }
        }
    }

    fn poll_previews(&mut self, ctx: &egui::Context) {
        for (request_id, result) in self.preview_results.try_iter() {
            if request_id != self.request_id {
                continue;
            }
            match result {
                Ok(mut preview) => {
                    let rgba = std::mem::take(&mut preview.rgba);
                    let image = egui::ColorImage::from_rgba_unmultiplied(preview.size, &rgba);
                    let texture =
                        ctx.load_texture("dataset image", image, egui::TextureOptions::LINEAR);
                    self.preview = Some((preview, texture));
                }
                Err(error) => self.error = Some(error.to_string()),
            }
        }
    }

    fn adjacent_project(&self, step: isize) -> Option<usize> {
        self.project?
            .checked_add_signed(step)
            .filter(|index| *index < self.projects.len())
    }

    fn adjacent_image(&self, step: isize) -> Option<usize> {
        let row = self.matching_images.binary_search(&self.image?).ok()?;
        self.matching_images
            .get(row.checked_add_signed(step)?)
            .copied()
    }

    fn action_available(&self, action: Action) -> bool {
        match action {
            Action::OpenPalette
            | Action::OpenWorkspace
            | Action::EditShortcuts
            | Action::ConnectCvat => true,
            Action::PythonJobCenter => self.projects_writable && self.project.is_some(),
            Action::FindImages => self.project.is_some(),
            Action::CreateProject => self.projects_writable,
            Action::RenameLabels | Action::MergeOrRetireLabels | Action::ImportMedia => {
                self.projects_writable && self.project.is_some()
            }
            Action::SelectAnnotationTool | Action::BoxAnnotationTool | Action::PolygonAnnotationTool => {
                self.image.is_some()
            }
            Action::DeleteAnnotation => self.selected_annotation.is_some(),
            Action::SaveAnnotations => self.annotations_dirty && self.image.is_some(),
            Action::PreviousProject => self.adjacent_project(-1).is_some(),
            Action::NextProject => self.adjacent_project(1).is_some(),
            Action::PreviousImage => self.adjacent_image(-1).is_some(),
            Action::NextImage => self.adjacent_image(1).is_some(),
            Action::ToggleAnnotations => self.image.is_some(),
        }
    }

    fn run_action(&mut self, ctx: &egui::Context, action: Action) -> (bool, bool) {
        match action {
            Action::OpenPalette | Action::EditShortcuts => {
                let mut palette = Palette::open(ctx);
                if action == Action::EditShortcuts {
                    palette.open_editor();
                }
                self.palette = Some(palette);
            }
            Action::ConnectCvat => {
                self.dialog_return_focus = self
                    .focus_after_palette
                    .take()
                    .or_else(|| ctx.memory(|memory| memory.focused()));
                let project = self
                    .workspace
                    .as_ref()
                    .zip(self.project)
                    .filter(|_| self.projects_writable)
                    .map(|(workspace, index)| {
                        (
                            workspace.root().to_path_buf(),
                            self.projects[index].id.clone(),
                        )
                    });
                self.cvat_dialog = Some(CvatDialog::for_project(project));
                ctx.request_repaint();
            }
            Action::PythonJobCenter => {
                self.dialog_return_focus = self
                    .focus_after_palette
                    .take()
                    .or_else(|| ctx.memory(|memory| memory.focused()));
                self.job_center = Some(JobCenterDialog::new(ctx.clone()));
                ctx.request_repaint();
            }
            Action::CreateProject
            | Action::RenameLabels
            | Action::MergeOrRetireLabels
            | Action::ImportMedia => {
                let form = if action == Action::CreateProject {
                    Some(ProjectDialog::create())
                } else if let (Some(workspace), Some(index)) = (&self.workspace, self.project) {
                    let project_id = &self.projects[index].id;
                    if action == Action::ImportMedia {
                        Some(ProjectDialog::import_media(project_id.clone()))
                    } else {
                        match workspace.project_classes(project_id) {
                            Ok(classes) if action == Action::MergeOrRetireLabels => {
                                Some(ProjectDialog::map_labels(project_id.clone(), classes))
                            }
                            Ok(classes) => Some(ProjectDialog::rename(project_id.clone(), classes)),
                            Err(error) => {
                                self.project_action_error =
                                    Some(format!("Could not load project labels. {error}"));
                                None
                            }
                        }
                    }
                } else {
                    None
                };
                if let Some(form) = form {
                    self.dialog_return_focus = self
                        .focus_after_palette
                        .take()
                        .or_else(|| ctx.memory(|memory| memory.focused()));
                    self.project_dialog = Some(form);
                    self.project_action_error = None;
                    ctx.request_repaint();
                }
            }
            Action::OpenWorkspace | Action::FindImages => {
                if let Some(id) = action.focus_target() {
                    ctx.memory_mut(|memory| memory.request_focus(id));
                }
            }
            Action::PreviousProject | Action::NextProject => {
                let step = if action == Action::PreviousProject {
                    -1
                } else {
                    1
                };
                if let Some(index) = self.adjacent_project(step) {
                    self.select_project(Some(index));
                    return (true, false);
                }
            }
            Action::PreviousImage | Action::NextImage => {
                let step = if action == Action::PreviousImage {
                    -1
                } else {
                    1
                };
                if let Some(index) = self.adjacent_image(step) {
                    self.select_image(Some(index));
                    return (false, true);
                }
            }
            Action::ToggleAnnotations => self.show_annotations = !self.show_annotations,
            Action::SelectAnnotationTool => {
                self.annotation_tool = AnnotationTool::Select;
                self.drawing_box = false;
                self.box_start = None;
                self.current_box = None;
                self.polygon_points.clear();
            }
            Action::BoxAnnotationTool => {
                self.annotation_tool = AnnotationTool::Box;
                self.drawing_box = false;
                self.box_start = None;
                self.current_box = None;
                self.polygon_points.clear();
            }
            Action::PolygonAnnotationTool => {
                self.annotation_tool = AnnotationTool::Polygon;
                self.drawing_box = false;
                self.box_start = None;
                self.current_box = None;
                self.polygon_points.clear();
            }
            Action::DeleteAnnotation => {
                if let (Some(id), Some(workspace), Some(index)) =
                    (self.selected_annotation.clone(), &self.workspace, self.image)
                {
                    let media_id = &self.images[index].id;
                    let project_id = &self.projects[self.project.unwrap()].id;
                    match workspace.delete_annotation(&id) {
                        Ok(()) => {
                            self.annotations.retain(|a| a.id != id);
                            self.selected_annotation = None;
                            self.annotations_dirty = true;
                            // Reload annotations to reflect deletion
                            if let Ok(preview) = workspace.preview(&self.images[index]) {
                                self.annotations = preview
                                    .annotations
                                    .into_iter()
                                    .enumerate()
                                    .map(|(i, ann)| EditableAnnotation {
                                        id: format!("ann-{i}"),
                                        label: ann.label,
                                        class_id: String::new(),
                                        shape: ann.shape,
                                        model_generated: ann.model_generated,
                                        saved: true,
                                    })
                                    .collect();
                            }
                            let _ = media_id;
                            let _ = project_id;
                        }
                        Err(error) => self.error = Some(error.to_string()),
                    }
                }
            }
            Action::SaveAnnotations => {
                if let (Some(workspace), Some(index)) = (&self.workspace, self.image) {
                    let project_id = &self.projects[self.project.unwrap()].id;
                    let media_id = &self.images[index].id;
                    let default_class = workspace
                        .project_classes(project_id)
                        .ok()
                        .and_then(|classes| classes.first().map(|c| c.id.clone()))
                        .unwrap_or_default();
                    for ann in &mut self.annotations {
                        if ann.saved {
                            continue;
                        }
                        let class_id = if ann.class_id.is_empty() {
                            &default_class
                        } else {
                            &ann.class_id
                        };
                        if class_id.is_empty() {
                            self.error = Some("No class available for annotation.".into());
                            break;
                        }
                        let (coordinates, bbox, area) = match &ann.shape {
                            Shape::Box { min, max } => {
                                let coords = serde_json::to_string(&serde_json::json!({"x": min.x, "y": min.y})).unwrap_or_default();
                                let bbox_json = serde_json::to_string(&serde_json::json!({"x": min.x, "y": min.y, "w": max.x - min.x, "h": max.y - min.y})).unwrap_or_default();
                                let area = (max.x - min.x) * (max.y - min.y);
                                (coords, bbox_json, area)
                            }
                            Shape::Polygon(vertices) => {
                                let points: Vec<serde_json::Value> = vertices.iter().map(|v| serde_json::json!({"x": v.x, "y": v.y})).collect();
                                let coords = serde_json::to_string(&serde_json::json!({"points": points})).unwrap_or_default();
                                let bbox_json = serde_json::to_string(&serde_json::json!({"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0})).unwrap_or_default();
                                let area = 0.0;
                                (coords, bbox_json, area)
                            }
                        };
                        match workspace.create_annotation(
                            project_id,
                            media_id,
                            class_id,
                            match &ann.shape {
                                Shape::Box { .. } => "box",
                                Shape::Polygon { .. } => "polygon",
                            },
                            &coordinates,
                            &bbox,
                            area as f64,
                            ann.model_generated,
                        ) {
                            Ok(_) => {
                                ann.saved = true;
                                ann.label = workspace
                                    .project_classes(project_id)
                                    .ok()
                                    .and_then(|classes| {
                                        classes.iter().find(|c| c.id == *class_id).map(|c| c.name.clone())
                                    })
                                    .unwrap_or_else(|| ann.label.clone());
                            }
                            Err(error) => {
                                self.error = Some(error.to_string());
                                break;
                            }
                        }
                    }
                    self.annotations_dirty = !self.annotations.iter().any(|a| !a.saved);
                    if self.error.is_none() {
                        self.error = None;
                    }
                }
            }
        }
        (false, false)
    }

    fn shortcut_action(&self, ctx: &egui::Context) -> Option<Action> {
        let editing = ctx.memory(|memory| {
            memory.focused().is_some_and(|id| {
                id == egui::Id::new("workspace_path") || id == egui::Id::new("image_filter")
            })
        });
        COMMANDS.iter().find_map(|command| {
            let shortcut = self.shortcuts.shortcut(command)?;
            if (command.navigation || shortcut.modifiers.alt) && editing
                || !self.action_available(command.action)
            {
                return None;
            }
            commands::take_key(ctx, shortcut, command.navigation).then_some(command.action)
        })
    }

    fn handle_commands(&mut self, ctx: &egui::Context, ime_active: bool) -> (bool, bool) {
        if self.palette.is_none() && !ime_active {
            if let Some(action) = self.shortcut_action(ctx) {
                let changed = self.run_action(ctx, action);
                if self.palette.is_none() {
                    return changed;
                }
            }
        }
        if self.palette.is_none() {
            return (false, false);
        }
        let available: Vec<_> = COMMANDS
            .iter()
            .copied()
            .filter(|command| {
                command.action != Action::OpenPalette && self.action_available(command.action)
            })
            .collect();
        if let Some(palette) = &mut self.palette {
            let outcome = palette.show(ctx, &available, &mut self.shortcuts, ime_active);
            if !matches!(outcome, Outcome::StayOpen) {
                self.focus_after_palette = self.palette.take().and_then(Palette::return_focus);
                ctx.request_repaint();
                if let Outcome::Run(action) = outcome {
                    if let Some(id) = action.focus_target() {
                        self.focus_after_palette = Some(id);
                    } else {
                        return self.run_action(ctx, action);
                    }
                }
            }
        }
        (false, false)
    }

    fn handle_project_dialog(&mut self, ctx: &egui::Context, ime_active: bool) -> (bool, bool) {
        let (Some(form), Some(workspace)) = (&mut self.project_dialog, &self.workspace) else {
            return (false, false);
        };
        let outcome = form.show(ctx, workspace, ime_active);
        if matches!(outcome, ProjectOutcome::Open) {
            return (false, false);
        }
        self.project_dialog = None;
        self.focus_after_palette = self.dialog_return_focus.take();
        ctx.request_repaint();
        match outcome {
            ProjectOutcome::Created(id) | ProjectOutcome::MediaChanged(id) => {
                match workspace.projects() {
                    Ok(projects) => {
                        let index = projects.iter().position(|project| project.id == id);
                        self.projects = projects;
                        self.image_filter.clear();
                        self.select_project(index);
                        (true, false)
                    }
                    Err(error) => {
                        self.project_action_error = Some(format!(
                            "Project saved. Reopen the workspace to reload the list: {error}"
                        ));
                        (false, false)
                    }
                }
            }
            ProjectOutcome::LabelsChanged => {
                self.select_image(self.image);
                (false, true)
            }
            ProjectOutcome::Open | ProjectOutcome::Cancel => (false, false),
        }
    }

    fn show(&mut self, ctx: &egui::Context) {
        let previous_restore = self.focus_after_palette.take();
        self.poll_previews(ctx);
        let ime_active = commands::observe_ime(ctx, &mut self.ime_composing);
        let (project_changed, image_changed) = if let Some(dialog) = &mut self.job_center {
            let workspace_path = self.workspace.as_ref().map(|workspace| workspace.root().to_path_buf());
            let project_id = self.project.map(|index| self.projects[index].id.clone());
            if !dialog.show(ctx, workspace_path.as_ref(), project_id.as_deref()) {
                self.job_center = None;
                self.focus_after_palette = self.dialog_return_focus.take();
                ctx.request_repaint();
            }
            (false, false)
        } else if let Some(dialog) = &mut self.cvat_dialog {
            if dialog.show(ctx, ime_active) {
                self.cvat_dialog = None;
                self.focus_after_palette = self.dialog_return_focus.take();
                ctx.request_repaint();
            }
            (false, false)
        } else if self.project_dialog.is_some() {
            self.handle_project_dialog(ctx, ime_active)
        } else {
            self.handle_commands(ctx, ime_active)
        };

        egui::TopBottomPanel::top("title").show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.heading("VisionStudio");
                let mut palette = egui::Button::new("Commands");
                if let Some(shortcut) = self.shortcuts.binding(Action::OpenPalette) {
                    palette = palette.shortcut_text(ctx.format_shortcut(&shortcut));
                }
                if ui.add(palette).clicked()
                    && self.palette.is_none()
                    && self.project_dialog.is_none()
                    && self.cvat_dialog.is_none()
                    && self.job_center.is_none()
                {
                    self.run_action(ctx, Action::OpenPalette);
                    ctx.request_repaint();
                }
            });
            ui.label(if self.projects_writable {
                "Rust workspace"
            } else {
                "Read-only workspace explorer"
            });
            if let Some(error) = &self.project_action_error {
                ui.label(error);
            }
            ui.horizontal(|ui| {
                let label = ui.label("Workspace folder");
                let path = ui
                    .add(
                        egui::TextEdit::singleline(&mut self.workspace_path)
                            .id(egui::Id::new("workspace_path"))
                            .desired_width((ui.available_width() - 85.0).max(80.0)),
                    )
                    .labelled_by(label.id);
                if ui.button("Open").clicked()
                    || (!ime_active
                        && self.palette.is_none()
                        && self.project_dialog.is_none()
                        && self.cvat_dialog.is_none()
                        && path.lost_focus()
                        && ui.input(|input| input.key_pressed(Key::Enter)))
                {
                    let root = PathBuf::from(&self.workspace_path);
                    self.open_workspace(&root);
                }
            });
            if let Some(error) = &self.workspace_error {
                ui.label(format!(
                    "{error}. Choose a folder containing vision_studio.db."
                ));
                if let Some(workspace) = &self.workspace {
                    ui.label(format!("Open workspace: {}", workspace.root().display()));
                }
            }
            ui.label("Open Commands to find actions and customize keyboard shortcuts.");
        });

        egui::SidePanel::left("catalog")
            .default_width(280.0)
            .show(ctx, |ui| {
                ui.heading("Projects");
                let mut project_selection = None;
                egui::ScrollArea::vertical()
                    .id_salt("projects")
                    .max_height(ui.available_height() * 0.38)
                    .show(ui, |ui| {
                        for (index, project) in self.projects.iter().enumerate() {
                            let label =
                                format!("{} · {} images", project.name, project.image_count);
                            let selected = self.project == Some(index);
                            let response = ui.selectable_label(selected, label);
                            if response.gained_focus() || (selected && project_changed) {
                                response.scroll_to_me(None);
                            }
                            if response.clicked() {
                                project_selection = Some(index);
                            }
                        }
                    });
                if let Some(index) = project_selection {
                    self.select_project(Some(index));
                }

                ui.separator();
                ui.heading("Images");
                self.show_images(
                    ui,
                    image_changed || project_changed || project_selection.is_some(),
                );
            });

        egui::CentralPanel::default().show(ctx, |ui| {
            if let Some(project) = self.project.map(|index| &self.projects[index]) {
                ui.heading(&project.name);
                ui.label(format!(
                    "{} · {} images",
                    project.task_type, project.image_count
                ));
            }
            if let Some(image) = self.image.map(|index| &self.images[index]) {
                ui.strong(&image.filename);
                ui.label(format!("Annotation status: {}", image.status));
            }
            if let Some(error) = &self.error {
                ui.label(format!(
                    "Could not open the image catalog or preview. {error}"
                ));
            } else if self.preview.is_some() {
                let (preview, texture) = self.preview.take().unwrap();
                self.draw_annotation_canvas(ui, &preview, &texture);
                self.preview = Some((preview, texture));
            } else if self.image.is_some() {
                ui.spinner();
                ui.label("Loading image preview…");
            } else if !self.images.is_empty() {
                ui.label("No images match your search.");
            } else if self.project.is_some() {
                ui.label("This project has no images.");
            } else if self.workspace.is_some() {
                ui.label("This workspace has no projects.");
            } else {
                ui.label("Open a workspace folder to browse projects and images.");
            }
        });
        if self.palette.is_none()
            && self.project_dialog.is_none()
            && self.cvat_dialog.is_none()
            && self.job_center.is_none()
        {
            // Egui still applies the last modal layer for one frame after dismissal.
            if let Some(id) = self.focus_after_palette.or(previous_restore) {
                ctx.memory_mut(|memory| memory.request_focus(id));
            }
            if self.focus_after_palette.is_some() {
                ctx.request_repaint();
            }
        }
    }

    fn show_images(&mut self, ui: &mut egui::Ui, selection_changed: bool) {
        let label = ui.label("Search filenames");
        let field = ui
            .add(
                egui::TextEdit::singleline(&mut self.image_filter)
                    .id(egui::Id::new("image_filter"))
                    .desired_width(f32::INFINITY),
            )
            .labelled_by(label.id);
        if field.changed() {
            self.filter_images();
        }
        ui.label(format!(
            "{} of {} images",
            self.matching_images.len(),
            self.images.len()
        ));

        let row_height = ui.spacing().interact_size.y;
        let mut area = egui::ScrollArea::vertical().id_salt(("images", self.project));
        if let Some(row) = self
            .image
            .and_then(|index| self.matching_images.binary_search(&index).ok())
        {
            if field.changed()
                || ((selection_changed || self.visible_rows.is_empty())
                    && !self.visible_rows.contains(&row))
            {
                area = area.vertical_scroll_offset(
                    row as f32 * (row_height + ui.spacing().item_spacing.y),
                );
            }
        }

        let mut selection = None;
        self.visible_rows = area
            .show_rows(ui, row_height, self.matching_images.len(), |ui, rows| {
                for row in rows.clone() {
                    let index = self.matching_images[row];
                    let media = &self.images[index];
                    let response = ui
                        .push_id(&media.id, |ui| {
                            ui.add_sized(
                                [ui.available_width(), row_height],
                                egui::Button::selectable(
                                    self.image == Some(index),
                                    &media.filename,
                                )
                                .truncate(),
                            )
                        })
                        .inner;
                    if response.gained_focus() {
                        response.scroll_to_me(None);
                    }
                    if response.clicked() {
                        selection = Some(index);
                    }
                }
                rows
            })
            .inner;
        if let Some(index) = selection {
            self.select_image(Some(index));
        }
    }

    /// Renders the image with annotation overlays and handles mouse interaction for
    /// selecting, drawing, and editing box/polygon annotations.
    fn draw_annotation_canvas(
        &mut self,
        ui: &mut egui::Ui,
        preview: &Preview,
        texture: &egui::TextureHandle,
    ) {
        let source = texture.size_vec2();
        let available = ui.available_size();
        let scale = (available.x / source.x)
            .min((available.y * 0.76) / source.y)
            .clamp(0.01, 1.0);
        self.annotation_scale = scale;
        let rect = ui
            .add(egui::Image::new((texture.id(), source * scale)))
            .rect;
        self.annotation_offset = rect.left_top();

        let to_screen = |point: Point, scale: f32, offset: Pos2| {
            Pos2::new(
                rect.left() + point.x / preview.source_size[0] * rect.width() + offset.x,
                rect.top() + point.y / preview.source_size[1] * rect.height() + offset.y,
            )
        };
        let from_screen = |screen: Pos2, scale: f32, offset: Pos2| {
            Point {
                x: (screen.x - rect.left() - offset.x) / rect.width() * preview.source_size[0],
                y: (screen.y - rect.top() - offset.y) / rect.height() * preview.source_size[1],
            }
        };

        // Show annotation info and tool bar
        ui.label(format!(
            "{} × {} px · {} annotations",
            preview.source_size[0],
            preview.source_size[1],
            self.annotations.len()
        ));
        if preview.skipped_annotations > 0 {
            ui.label(format!(
                "Skipped {} unsupported or invalid annotations.",
                preview.skipped_annotations
            ));
        }
        ui.horizontal(|ui| {
            let tool_label = match self.annotation_tool {
                AnnotationTool::Select => "Select",
                AnnotationTool::Box => "Box (B)",
                AnnotationTool::Polygon => "Polygon (P)",
            };
            ui.label(format!("Tool: {tool_label}"));
            if ui.button("Save (Ctrl+S)").clicked() && self.annotations_dirty {
                // Handled via keyboard shortcut
            }
            if let Some(id) = &self.selected_annotation {
                ui.label(format!("Selected: {id}"));
                if ui.button("Delete (Del)").clicked() {
                    // Handled via keyboard shortcut
                }
            }
        });

        let painter = ui.painter().with_clip_rect(rect);
        if self.show_annotations {
            for ann in &self.annotations {
                let color = if ann.model_generated {
                    Color32::YELLOW
                } else if self.selected_annotation.as_ref() == Some(&ann.id) {
                    Color32::from_rgb(255, 165, 0) // Orange for selected
                } else {
                    Color32::LIGHT_GREEN
                };
                let stroke = Stroke::new(2.0_f32, color);
                let center = ann.center(scale, self.annotation_offset, preview);
                match &ann.shape {
                    Shape::Box { min, max } => {
                        let screen_min = to_screen(*min, scale, self.annotation_offset);
                        let screen_max = to_screen(*max, scale, self.annotation_offset);
                        painter.rect_stroke(
                            Rect::from_min_max(screen_min, screen_max),
                            0.0,
                            stroke,
                            egui::StrokeKind::Middle,
                        );
                        painter.circle_filled(center, 3.0, color);
                    }
                    Shape::Polygon(vertices) => {
                        let points: Vec<Pos2> = vertices
                            .iter()
                            .map(|v| to_screen(*v, scale, self.annotation_offset))
                            .collect();
                        if points.len() >= 2 {
                            for pair in points.windows(2) {
                                painter.line_segment([pair[0], pair[1]], stroke);
                            }
                        }
                        if points.len() >= 3 {
                            painter.line_segment(
                                [points[points.len() - 1], points[0]],
                                stroke,
                            );
                        }
                        for v in vertices {
                            let p = to_screen(*v, scale, self.annotation_offset);
                            painter.circle_filled(p, 3.0, color);
                        }
                        painter.circle_filled(center, 3.0, color);
                    }
                }
                let label_pos = Pos2::new(center.x, center.y - 12.0);
                painter.text(
                    label_pos,
                    egui::Align2::CENTER_CENTER,
                    &ann.label,
                    egui::FontId::proportional(12.0),
                    color,
                );
            }
        }

        // Draw in-progress box
        if let (Some(start), Some(current)) = (self.box_start, self.current_box) {
            let stroke = Stroke::new(2.0_f32, Color32::from_rgb(0, 255, 255));
            painter.rect_stroke(
                Rect::from_min_max(start, current.max),
                0.0,
                stroke,
                egui::StrokeKind::Middle,
            );
        }

        // Draw in-progress polygon
        if self.polygon_points.len() >= 2 {
            let stroke = Stroke::new(2.0_f32, Color32::from_rgb(0, 255, 255));
            let screen_points: Vec<Pos2> = self
                .polygon_points
                .iter()
                .map(|p| to_screen(Point { x: p.x, y: p.y }, scale, self.annotation_offset))
                .collect();
            if screen_points.len() >= 2 {
                for pair in screen_points.windows(2) {
                    painter.line_segment([pair[0], pair[1]], stroke);
                }
            }
            for p in &screen_points {
                painter.circle_filled(*p, 3.0, Color32::from_rgb(0, 255, 255));
            }
        }

        // Handle mouse interaction for annotation
        let image_response = ui.interact(
            rect,
            egui::Id::new("annotation_canvas"),
            egui::Sense::click_and_drag(),
        );
        if image_response.hovered() {
            if let Some(pointer_pos) = ui.ctx().input(|i| i.pointer.hover_pos()) {
                match self.annotation_tool {
                    AnnotationTool::Box => {
                        if image_response.drag_started() {
                            self.drawing_box = true;
                            self.box_start = Some(pointer_pos);
                            self.current_box =
                                Some(egui::Rect::from_min_size(pointer_pos, egui::Vec2::ZERO));
                        } else if self.drawing_box {
                            if let Some(start) = self.box_start {
                                let min = Pos2::new(
                                    start.x.min(pointer_pos.x),
                                    start.y.min(pointer_pos.y),
                                );
                                let max = Pos2::new(
                                    start.x.max(pointer_pos.x),
                                    start.y.max(pointer_pos.y),
                                );
                                self.current_box =
                                    Some(egui::Rect::from_min_max(min, max));
                            }
                        }
                        if image_response.drag_stopped() {
                            if let (Some(start), Some(rect)) =
                                (self.box_start, self.current_box)
                            {
                                let p1 = from_screen(start, scale, self.annotation_offset);
                                let p2 = from_screen(rect.max, scale, self.annotation_offset);
                                let min = Point {
                                    x: p1.x.min(p2.x),
                                    y: p1.y.min(p2.y),
                                };
                                let max = Point {
                                    x: p1.x.max(p2.x),
                                    y: p1.y.max(p2.y),
                                };
                                if (max.x - min.x).abs() > 5.0
                                    && (max.y - min.y).abs() > 5.0
                                {
                                    let default_class = self
                                        .project
                                        .and_then(|index| {
                                            self.workspace.as_ref().and_then(|w| {
                                                w.project_classes(
                                                    &self.projects[index].id,
                                                ).ok()
                                            })
                                        })
                                        .and_then(|classes| classes.first().map(|c| c.id.clone()))
                                        .unwrap_or_default();
                                    self.annotations.push(EditableAnnotation {
                                        id: format!("ann-{}", self.annotations.len()),
                                        label: "New".to_string(),
                                        class_id: default_class,
                                        shape: Shape::Box { min, max },
                                        model_generated: false,
                                        saved: false,
                                    });
                                    self.annotations_dirty = true;
                                }
                                self.drawing_box = false;
                                self.box_start = None;
                                self.current_box = None;
                            }
                        }
                    }
                    AnnotationTool::Polygon => {
                        if image_response.clicked() {
                            let world = from_screen(pointer_pos, scale, self.annotation_offset);
                            self.polygon_points
                                .push(Pos2::new(world.x, world.y));
                        }
                    }
                    AnnotationTool::Select => {
                        if image_response.clicked() {
                            let mut found = None;
                            for ann in &self.annotations {
                                let c = ann.center(scale, self.annotation_offset, preview);
                                if pointer_pos.distance(c) < 10.0 {
                                    found = Some(ann.id.clone());
                                    break;
                                }
                            }
                            self.selected_annotation = found;
                        }
                    }
                }
            }
        }

        if image_response.drag_stopped() && self.annotation_tool == AnnotationTool::Box {
            self.drawing_box = false;
            self.box_start = None;
            self.current_box = None;
        }
    }
}

impl eframe::App for Studio {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        self.show(ctx);
    }
}

fn load_previews(
    ctx: egui::Context,
    requests: Receiver<PreviewRequest>,
    results: Sender<PreviewResult>,
) {
    while let Ok(first) = requests.recv() {
        let (request_id, root, media) = requests.try_iter().last().unwrap_or(first);
        let preview = Workspace::open(&root).and_then(|workspace| workspace.preview(&media));
        if results.send((request_id, preview)).is_err() {
            break;
        }
        ctx.request_repaint();
    }
}


#[cfg(test)]
mod tests {
    use super::*;
    use egui::Modifiers;
    use rusqlite::Connection;

    fn append_key_releases(events: &mut Vec<egui::Event>) {
        let releases: Vec<_> = events
            .iter()
            .filter_map(|event| {
                if let egui::Event::Key {
                    key,
                    physical_key,
                    pressed: true,
                    modifiers,
                    ..
                } = event
                {
                    return Some(egui::Event::Key {
                        key: *key,
                        physical_key: *physical_key,
                        pressed: false,
                        repeat: false,
                        modifiers: *modifiers,
                    });
                }
                None
            })
            .collect();
        events.extend(releases);
    }

    #[test]
    fn migration_requires_exactly_two_paths() {
        let args = |paths: &[&str]| {
            paths
                .iter()
                .copied()
                .map(OsString::from)
                .collect::<Vec<_>>()
        };
        assert_eq!(
            migration_paths(args(&["source folder", "new workspace"]).into_iter()).unwrap(),
            ("source folder".into(), "new workspace".into()),
        );
        for paths in [&[][..], &["source"][..], &["source", "target", "extra"][..]] {
            assert!(migration_paths(args(paths).into_iter()).is_err());
        }
    }

    #[test]
    fn palette_search_runs_actions_and_restores_focus() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let db = Connection::open(fixture.path().join("vision_studio.db"))?;
        db.execute_batch(
            "CREATE TABLE projects (id TEXT, name TEXT, task_type TEXT);
             CREATE TABLE media_assets (id TEXT, project_id TEXT, filename TEXT,
                 annotation_status TEXT, file_path TEXT, mime_type TEXT);
             INSERT INTO projects VALUES ('p', 'First', 'detection'), ('q', 'Second', 'detection');
             INSERT INTO media_assets VALUES
                ('a', 'p', 'a.png', 'unannotated', 'storage/a.png', 'image/png'),
                ('b', 'p', 'b.png', 'unannotated', 'storage/b.png', 'image/png');",
        )?;
        drop(db);
        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), fixture.path().to_path_buf());
        let frame = |studio: &mut Studio, mut events: Vec<egui::Event>| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1140.0, 760.0))),
                    events,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let command = Modifiers {
            ctrl: true,
            command: true,
            ..Modifiers::NONE
        };
        let search = egui::Id::new("image_filter");
        let palette_search = egui::Id::new("command_search");
        let open_palette = key(Key::K, command);
        let enter = key(Key::Enter, Modifiers::NONE);

        frame(&mut studio, vec![]);
        frame(&mut studio, vec![key(Key::F, command)]);
        assert!(ctx.memory(|memory| memory.has_focus(search)));
        frame(&mut studio, vec![key(Key::K, command | Modifiers::SHIFT)]);
        assert!(studio.palette.is_none());

        frame(&mut studio, vec![open_palette.clone()]);
        assert!(studio.palette.is_some());
        frame(&mut studio, vec![]);
        assert!(ctx.memory(|memory| memory.has_focus(palette_search)));
        frame(&mut studio, vec![key(Key::ArrowRight, Modifiers::ALT)]);
        assert_eq!(studio.project, Some(0));
        frame(&mut studio, vec![key(Key::Tab, Modifiers::NONE)]);
        assert!(!ctx.memory(|memory| memory.has_focus(search)));
        frame(&mut studio, vec![key(Key::Escape, Modifiers::NONE)]);
        assert!(studio.palette.is_none());
        assert!(ctx.memory(|memory| memory.has_focus(search)));
        frame(&mut studio, vec![]);
        assert!(ctx.memory(|memory| memory.has_focus(search)));

        frame(&mut studio, vec![open_palette.clone()]);
        frame(&mut studio, vec![egui::Event::Text("image".into())]);
        frame(&mut studio, vec![key(Key::ArrowDown, Modifiers::NONE)]);
        frame(&mut studio, vec![enter.clone()]);
        assert_eq!(studio.image, Some(1));
        assert!(studio.palette.is_none());

        frame(&mut studio, vec![open_palette.clone()]);
        frame(
            &mut studio,
            vec![egui::Event::Text("no such command".into())],
        );
        frame(&mut studio, vec![enter.clone()]);
        assert!(studio.palette.is_some());
        frame(&mut studio, vec![key(Key::Escape, Modifiers::NONE)]);

        frame(
            &mut studio,
            vec![
                egui::Event::Ime(egui::ImeEvent::Preedit("に".into())),
                open_palette.clone(),
            ],
        );
        assert!(studio.palette.is_none());
        frame(
            &mut studio,
            vec![egui::Event::Ime(egui::ImeEvent::Commit(String::new()))],
        );
        frame(&mut studio, vec![open_palette.clone()]);
        frame(
            &mut studio,
            vec![egui::Event::Text("toggle annotation".into())],
        );
        frame(
            &mut studio,
            vec![
                egui::Event::Ime(egui::ImeEvent::Preedit("に".into())),
                enter,
            ],
        );
        assert!(studio.palette.is_some());
        assert!(studio.show_annotations);
        frame(
            &mut studio,
            vec![egui::Event::Ime(egui::ImeEvent::Disabled)],
        );
        frame(&mut studio, vec![key(Key::Escape, Modifiers::NONE)]);
        assert!(studio.palette.is_none());

        frame(&mut studio, vec![open_palette.clone()]);
        frame(
            &mut studio,
            vec![egui::Event::Text("TOGGLE ANNOTATION".into())],
        );
        frame(&mut studio, vec![key(Key::Enter, Modifiers::NONE)]);
        assert!(!studio.show_annotations);
        assert!(studio.palette.is_none());
        frame(&mut studio, vec![open_palette]);
        frame(
            &mut studio,
            vec![egui::Event::Text("open workspace".into())],
        );
        frame(&mut studio, vec![key(Key::Enter, Modifiers::NONE)]);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("workspace_path"))));
        Ok(())
    }

    #[test]
    fn opens_python_job_center_from_keyboard_command() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        create_workspace(&root)?;
        {
            let workspace = Workspace::open(&root)?;
            workspace.create_project(
                "Training project",
                vision_studio_engine::ProjectTemplate::Detection,
                &["Object"],
            )?;
        }
        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), root);
        let frame = |studio: &mut Studio, mut events: Vec<egui::Event>| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(
                        Pos2::ZERO,
                        egui::vec2(1140.0, 760.0),
                    )),
                    events,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let command = Modifiers {
            ctrl: true,
            command: true,
            ..Modifiers::NONE
        };

        frame(&mut studio, vec![]);
        frame(&mut studio, vec![key(Key::K, command)]);
        frame(
            &mut studio,
            vec![egui::Event::Text("python training jobs".into())],
        );
        frame(&mut studio, vec![key(Key::Enter, Modifiers::NONE)]);
        assert!(studio.job_center.is_some());
        Ok(())
    }

    #[test]
    fn remaps_and_switches_profiles_using_only_keys() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), fixture.path().to_path_buf());
        let config = fixture.path().join("profile.json");
        studio.shortcuts = ShortcutProfile::load(Some(config.clone()));
        let frame = |studio: &mut Studio, mut events: Vec<egui::Event>| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1140.0, 760.0))),
                    events,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let ctrl = Modifiers {
            ctrl: true,
            ..Modifiers::COMMAND
        };
        let enter = key(Key::Enter, Modifiers::NONE);
        let tab = key(Key::Tab, Modifiers::NONE);
        let escape = key(Key::Escape, Modifiers::NONE);
        let workspace_path = egui::Id::new("workspace_path");
        let original = key(Key::K, ctrl);
        let remapped = key(Key::I, ctrl);

        frame(&mut studio, vec![]);
        frame(&mut studio, vec![key(Key::O, ctrl)]);
        assert!(ctx.memory(|memory| memory.has_focus(workspace_path)));
        frame(&mut studio, vec![original.clone()]);
        frame(
            &mut studio,
            vec![egui::Event::Text("keyboard shortcuts".into())],
        );
        frame(&mut studio, vec![enter.clone()]);
        frame(&mut studio, vec![]);
        for _ in 0..3 {
            frame(&mut studio, vec![tab.clone()]);
        }
        frame(&mut studio, vec![enter.clone()]);
        frame(&mut studio, vec![key(Key::O, ctrl)]);
        assert!(!config.exists());
        assert!(!ctx.memory(|memory| memory.has_focus(workspace_path)));
        frame(&mut studio, vec![escape.clone()]);
        assert!(studio.palette.is_some(), "first Escape cancels capture");

        for _ in 0..3 {
            frame(&mut studio, vec![tab.clone()]);
        }
        frame(&mut studio, vec![enter.clone()]);
        frame(
            &mut studio,
            vec![
                egui::Event::Ime(egui::ImeEvent::Preedit("に".into())),
                remapped.clone(),
            ],
        );
        assert!(!config.exists(), "composition does not assign a shortcut");
        frame(
            &mut studio,
            vec![egui::Event::Ime(egui::ImeEvent::Disabled)],
        );
        frame(&mut studio, vec![remapped.clone()]);
        assert_eq!(
            ShortcutProfile::load(Some(config.clone()))
                .binding(Action::OpenPalette)
                .unwrap()
                .logical_key,
            Key::I
        );

        frame(&mut studio, vec![escape.clone()]);
        frame(&mut studio, vec![]);
        assert!(studio.palette.is_none());
        assert!(ctx.memory(|memory| memory.has_focus(workspace_path)));
        frame(&mut studio, vec![original.clone()]);
        assert!(studio.palette.is_none());
        frame(&mut studio, vec![remapped.clone()]);
        assert!(studio.palette.is_some());
        let manage_profiles = |studio: &mut Studio| {
            frame(studio, vec![egui::Event::Text("keyboard shortcuts".into())]);
            frame(studio, vec![enter.clone()]);
            frame(studio, vec![]);
            frame(studio, vec![tab.clone()]);
            frame(studio, vec![enter.clone()]);
            frame(studio, vec![]);
            assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("new_shortcut_profile"))));
        };
        manage_profiles(&mut studio);
        frame(&mut studio, vec![egui::Event::Text("AZERTY".into())]);
        frame(&mut studio, vec![tab.clone()]);
        frame(&mut studio, vec![enter.clone()]);
        assert_eq!(
            ShortcutProfile::load(Some(config.clone())).active_name(),
            "AZERTY"
        );
        frame(&mut studio, vec![escape.clone()]);
        frame(&mut studio, vec![]);
        frame(&mut studio, vec![remapped.clone()]);
        assert!(studio.palette.is_none());
        frame(&mut studio, vec![original]);
        assert!(studio.palette.is_some());

        manage_profiles(&mut studio);
        // Create, Back, Use Default. The active profile is disabled.
        for _ in 0..3 {
            frame(&mut studio, vec![tab.clone()]);
        }
        frame(
            &mut studio,
            vec![
                egui::Event::Ime(egui::ImeEvent::Preedit("に".into())),
                enter.clone(),
            ],
        );
        assert_eq!(studio.shortcuts.active_name(), "AZERTY");
        frame(
            &mut studio,
            vec![egui::Event::Ime(egui::ImeEvent::Disabled)],
        );
        frame(&mut studio, vec![enter]);
        assert_eq!(ShortcutProfile::load(Some(config)).active_name(), "Default");
        frame(&mut studio, vec![escape]);
        frame(&mut studio, vec![]);
        frame(&mut studio, vec![remapped]);
        assert!(studio.palette.is_some());
        Ok(())
    }

    #[test]
    fn creates_and_renames_project_labels_using_only_keys() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        create_workspace(&root)?;
        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), root.clone());
        let frame = |studio: &mut Studio, mut events: Vec<egui::Event>| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1140.0, 760.0))),
                    events,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let ctrl = Modifiers {
            ctrl: true,
            ..Modifiers::COMMAND
        };
        let enter = key(Key::Enter, Modifiers::NONE);
        let tab = key(Key::Tab, Modifiers::NONE);
        let palette = key(Key::K, ctrl);
        let workspace_path = egui::Id::new("workspace_path");
        let open_form = |studio: &mut Studio, query: &str| {
            frame(studio, vec![palette.clone()]);
            frame(studio, vec![egui::Event::Text(query.into())]);
            frame(studio, vec![enter.clone()]);
            frame(studio, vec![]);
            assert!(studio.project_dialog.is_some());
        };

        frame(&mut studio, vec![]);
        frame(&mut studio, vec![key(Key::O, ctrl)]);
        open_form(&mut studio, "new project");
        frame(&mut studio, vec![egui::Event::Text("Inspection".into())]);
        for _ in 0..3 {
            frame(&mut studio, vec![tab.clone()]);
        }
        frame(&mut studio, vec![enter.clone()]); // Image classification
        frame(&mut studio, vec![tab.clone()]); // Labels
        frame(&mut studio, vec![tab.clone()]); // Create
        frame(&mut studio, vec![enter.clone()]);
        frame(&mut studio, vec![]);
        assert!(studio.project_dialog.is_none());
        assert!(ctx.memory(|memory| memory.has_focus(workspace_path)));
        let project = &studio.projects[studio.project.unwrap()];
        let id = project.id.clone();
        assert_eq!(project.name, "Inspection");
        assert_eq!(project.task_type, "classification");
        let reopened = Workspace::open(&root)?;
        let original = reopened.project_classes(&id)?;
        assert_eq!(original[0].name, "Accepted");

        open_form(&mut studio, "rename project labels");
        frame(&mut studio, vec![enter.clone()]);
        frame(&mut studio, vec![]);
        frame(&mut studio, vec![key(Key::A, ctrl)]);
        frame(&mut studio, vec![egui::Event::Text("Passed".into())]);
        frame(&mut studio, vec![tab]);
        frame(&mut studio, vec![enter]);
        frame(&mut studio, vec![]);
        assert!(studio.project_dialog.is_none());
        assert!(ctx.memory(|memory| memory.has_focus(workspace_path)));
        let updated = reopened.project_classes(&id)?;
        let label = updated
            .iter()
            .find(|class| class.id == original[0].id)
            .unwrap();
        assert_eq!(label.name, "Passed");
        Ok(())
    }

    #[test]
    fn merges_and_retires_project_labels_using_only_keys() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        create_workspace(&root)?;
        let workspace = Workspace::open(&root)?;
        let project = workspace.create_project(
            "Vehicles",
            vision_studio_engine::ProjectTemplate::Detection,
            &["Car", "Spare", "Van"],
        )?;
        let classes = workspace.project_classes(&project)?;
        let db = Connection::open(root.join("vision_studio.db"))?;
        db.execute(
            "INSERT INTO media_assets VALUES ('m', ?1, 'image.png', 'storage/image.png',
             'image/png', 20, 20, 'completed', '2026-01-01')",
            [&project],
        )?;
        db.execute(
            r#"INSERT INTO annotations VALUES ('a', 'm', ?1, 'box', '{"x":1,"y":2}',
             '{"x":1,"y":2,"w":3,"h":4}', 12, 0, '2026-01-01', '2026-01-01')"#,
            [&classes[0].id],
        )?;
        let annotation_class = || -> rusqlite::Result<String> {
            db.query_row(
                "SELECT project_class_id FROM annotations WHERE id = 'a'",
                [],
                |row| row.get(0),
            )
        };

        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), root);
        let frame = |studio: &mut Studio, mut events: Vec<egui::Event>| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1140.0, 760.0))),
                    events,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let ctrl = Modifiers {
            ctrl: true,
            ..Modifiers::COMMAND
        };
        let enter = key(Key::Enter, Modifiers::NONE);
        let tab = key(Key::Tab, Modifiers::NONE);
        let open_mapping = |studio: &mut Studio| {
            frame(studio, vec![key(Key::K, ctrl)]);
            frame(studio, vec![egui::Event::Text("merge or retire".into())]);
            frame(studio, vec![enter.clone()]);
            frame(studio, vec![]);
            assert!(studio.project_dialog.is_some());
            frame(studio, vec![enter.clone()]); // First source label
            frame(studio, vec![]);
            frame(studio, vec![tab.clone()]);
            frame(studio, vec![tab.clone()]);
            frame(studio, vec![enter.clone()]); // Second replacement choice
            frame(studio, vec![]);
        };
        let confirm = |studio: &mut Studio| {
            frame(studio, vec![tab.clone()]);
            frame(studio, vec![enter.clone()]);
            frame(studio, vec![]);
        };

        frame(&mut studio, vec![]);
        frame(&mut studio, vec![key(Key::O, ctrl)]);
        open_mapping(&mut studio);
        assert_eq!(annotation_class()?, classes[0].id);
        frame(&mut studio, vec![key(Key::Escape, Modifiers::NONE)]);
        frame(&mut studio, vec![]);
        assert!(studio.project_dialog.is_none());
        assert_eq!(annotation_class()?, classes[0].id);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("workspace_path"))));

        open_mapping(&mut studio); // Car → Van
        confirm(&mut studio);
        assert!(studio.project_dialog.is_none());
        assert_eq!(annotation_class()?, classes[2].id);
        assert_eq!(workspace.project_classes(&project)?.len(), 2);

        open_mapping(&mut studio); // Spare → no replacement
        confirm(&mut studio);
        assert!(studio.project_dialog.is_none());
        assert_eq!(
            workspace.project_classes(&project)?,
            [vision_studio_engine::ProjectClass {
                id: classes[2].id.clone(),
                name: "Van".into(),
            }]
        );
        assert_eq!(annotation_class()?, classes[2].id);
        Ok(())
    }

    #[test]
    fn scans_and_imports_images_using_only_keys() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let root = fixture.path().join("workspace");
        let source = fixture.path().join("source");
        std::fs::create_dir(&source)?;
        let png = [
            137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82, 0, 0, 0, 1, 0, 0, 0, 1,
            8, 2, 0, 0, 0, 144, 119, 83, 222, 0, 0, 0, 12, 73, 68, 65, 84, 120, 156, 99, 248, 207,
            192, 0, 0, 3, 1, 1, 0, 201, 254, 146, 239, 0, 0, 0, 0, 73, 69, 78, 68, 174, 66, 96,
            130,
        ];
        std::fs::write(source.join("good.png"), png)?;
        std::fs::write(source.join("bad.png"), b"broken")?;
        create_workspace(&root)?;
        let workspace = Workspace::open(&root)?;
        let project = workspace.create_project(
            "Inspection",
            vision_studio_engine::ProjectTemplate::Detection,
            &["Object"],
        )?;
        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), root);
        let frame = |studio: &mut Studio, mut events: Vec<egui::Event>| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1140.0, 760.0))),
                    events,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let wait_for_button = |studio: &mut Studio| {
            let deadline = std::time::Instant::now() + std::time::Duration::from_secs(5);
            loop {
                frame(studio, vec![]);
                if studio
                    .project_dialog
                    .as_ref()
                    .is_some_and(ProjectDialog::import_ready_for_test)
                {
                    return;
                }
                assert!(
                    std::time::Instant::now() < deadline,
                    "import worker did not finish"
                );
                thread::sleep(std::time::Duration::from_millis(5));
            }
        };
        let ctrl = Modifiers {
            ctrl: true,
            ..Modifiers::COMMAND
        };
        let enter = key(Key::Enter, Modifiers::NONE);
        let tab = key(Key::Tab, Modifiers::NONE);

        frame(&mut studio, vec![]);
        frame(&mut studio, vec![key(Key::O, ctrl)]);
        frame(&mut studio, vec![key(Key::K, ctrl)]);
        frame(
            &mut studio,
            vec![egui::Event::Text("import project images".into())],
        );
        frame(&mut studio, vec![enter.clone()]);
        frame(&mut studio, vec![]);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("media_import_source"))));
        frame(
            &mut studio,
            vec![egui::Event::Text(source.to_string_lossy().into_owned())],
        );
        frame(&mut studio, vec![tab.clone()]);
        frame(&mut studio, vec![enter.clone()]);
        wait_for_button(&mut studio);
        assert!(workspace.images(&project)?.is_empty());

        frame(&mut studio, vec![tab.clone()]);
        frame(&mut studio, vec![enter.clone()]);
        wait_for_button(&mut studio);
        assert_eq!(workspace.images(&project)?.len(), 1);
        frame(&mut studio, vec![tab.clone()]);
        frame(&mut studio, vec![tab]);
        frame(&mut studio, vec![enter]);
        frame(&mut studio, vec![]);
        assert!(studio.project_dialog.is_none());
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("workspace_path"))));
        assert_eq!(studio.projects[0].image_count, 1);
        assert_eq!(studio.images[0].filename, "good.png");
        Ok(())
    }

    #[test]
    fn opens_and_closes_cvat_connection_with_the_keyboard() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), fixture.path().to_path_buf());
        let mut frame = |mut events: Vec<egui::Event>| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect: Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1140.0, 760.0))),
                    events,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let ctrl = Modifiers {
            ctrl: true,
            ..Modifiers::COMMAND
        };
        frame(vec![]);
        frame(vec![key(Key::O, ctrl)]);
        frame(vec![key(Key::K, ctrl)]);
        frame(vec![egui::Event::Text("connect to cvat".into())]);
        frame(vec![key(Key::Enter, Modifiers::NONE)]);
        frame(vec![]);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("cvat_server"))));
        frame(vec![key(Key::Tab, Modifiers::NONE)]);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("cvat_token"))));
        frame(vec![key(Key::Escape, Modifiers::NONE)]);
        frame(vec![]);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("workspace_path"))));
        assert!(studio.cvat_dialog.is_none());
        Ok(())
    }

    #[test]
    fn searches_and_browses_large_catalog_with_keys() -> vision_studio_engine::Result<()> {
        let fixture = tempfile::tempdir()?;
        let db_path = fixture.path().join("vision_studio.db");
        let db = Connection::open(&db_path)?;
        db.execute_batch(
            "CREATE TABLE projects (id TEXT, name TEXT, task_type TEXT);
             CREATE TABLE media_assets (id TEXT, project_id TEXT, filename TEXT,
                 annotation_status TEXT, file_path TEXT, mime_type TEXT);
             INSERT INTO projects VALUES ('p', 'Large catalog', 'detection');
             WITH RECURSIVE numbers(n) AS (SELECT 0 UNION ALL SELECT n + 1 FROM numbers WHERE n < 9999)
             INSERT INTO media_assets
             SELECT CAST(n AS TEXT), 'p', printf('image-%05d.png', n),
                    'unannotated', 'storage/sample.png', 'image/png'
             FROM numbers;",
        )?;
        drop(db);
        let original = std::fs::read(&db_path)?;
        let second = fixture.path().join("other workspace");
        std::fs::create_dir(&second)?;
        let second_db = second.join("vision_studio.db");
        std::fs::copy(&db_path, &second_db)?;
        Connection::open(&second_db)?.execute("UPDATE projects SET name = 'Other catalog'", [])?;
        let ctx = egui::Context::default();
        let mut studio = Studio::new(ctx.clone(), fixture.path().to_path_buf());
        let screen_rect = Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1140.0, 760.0)));
        let frame = |studio: &mut Studio, mut events: Vec<egui::Event>, modifiers| {
            append_key_releases(&mut events);
            let _ = ctx.run(
                egui::RawInput {
                    screen_rect,
                    events,
                    modifiers,
                    ..Default::default()
                },
                |ctx| studio.show(ctx),
            );
        };
        let key = |key, modifiers| egui::Event::Key {
            key,
            physical_key: None,
            pressed: true,
            repeat: false,
            modifiers,
        };
        let command = Modifiers {
            ctrl: true,
            command: true,
            ..Modifiers::NONE
        };

        frame(&mut studio, vec![], Modifiers::NONE);
        assert_eq!(studio.matching_images.len(), 10_000);
        assert!(studio.visible_rows.len() < 100);

        frame(&mut studio, vec![key(Key::F, command)], command);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("image_filter"))));
        frame(
            &mut studio,
            vec![egui::Event::Text("IMAGE-09".into())],
            Modifiers::NONE,
        );
        assert_eq!(studio.matching_images.len(), 1000);
        assert_eq!(studio.image, Some(9000));

        frame(
            &mut studio,
            vec![key(Key::ArrowDown, Modifiers::ALT)],
            Modifiers::ALT,
        );
        assert_eq!(studio.image, Some(9000));
        frame(
            &mut studio,
            vec![key(Key::Tab, Modifiers::NONE)],
            Modifiers::NONE,
        );
        assert!(!ctx.memory(|memory| memory.has_focus(egui::Id::new("image_filter"))));
        for _ in 0..50 {
            frame(
                &mut studio,
                vec![key(Key::ArrowDown, Modifiers::ALT)],
                Modifiers::ALT,
            );
        }
        assert_eq!(studio.image, Some(9050));
        assert!(studio.visible_rows.contains(&50));
        assert!(studio.visible_rows.len() < 100);

        frame(&mut studio, vec![key(Key::O, command)], command);
        assert!(ctx.memory(|memory| memory.has_focus(egui::Id::new("workspace_path"))));
        frame(&mut studio, vec![key(Key::A, command)], command);
        frame(
            &mut studio,
            vec![egui::Event::Text(
                fixture.path().join("missing").display().to_string(),
            )],
            Modifiers::NONE,
        );
        frame(
            &mut studio,
            vec![key(Key::Enter, Modifiers::NONE)],
            Modifiers::NONE,
        );
        assert!(studio.workspace_error.is_some());
        assert_eq!(studio.image, Some(9050));
        frame(&mut studio, vec![key(Key::O, command)], command);
        frame(&mut studio, vec![key(Key::A, command)], command);
        frame(
            &mut studio,
            vec![egui::Event::Text(second.display().to_string())],
            Modifiers::NONE,
        );
        frame(
            &mut studio,
            vec![key(Key::Enter, Modifiers::NONE)],
            Modifiers::NONE,
        );
        assert!(studio.workspace_error.is_none());
        assert_eq!(studio.projects[0].name, "Other catalog");
        assert_eq!(studio.matching_images.len(), 10_000);
        assert_eq!(studio.image, Some(0));
        assert!(studio.visible_rows.contains(&0));
        assert_eq!(std::fs::read(db_path)?, original);
        Ok(())
    }
}
