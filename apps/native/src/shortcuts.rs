use std::collections::BTreeMap;
use std::io::{self, Write};
use std::path::{Path, PathBuf};

use eframe::egui::{Key, KeyboardShortcut, Modifiers};
use serde::{Deserialize, Serialize};

use crate::commands::{Action, Command, COMMANDS};

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Binding {
    key: String,
    modifier: Modifier,
    shift: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum Modifier {
    Command,
    Alt,
}

impl Binding {
    fn capture(key: Key, modifiers: Modifiers) -> Result<Self, String> {
        let modifier =
            if modifiers.command && !modifiers.alt && !(modifiers.ctrl && modifiers.mac_cmd) {
                Modifier::Command
            } else if modifiers.alt && !(modifiers.command || modifiers.ctrl || modifiers.mac_cmd) {
                Modifier::Alt
            } else {
                return Err("Hold Ctrl (Cmd on Mac) or Alt, with optional Shift.".into());
            };
        let binding = Self {
            key: key.name().into(),
            modifier,
            shift: modifiers.shift,
        };
        binding.shortcut()?;
        Ok(binding)
    }

    fn shortcut(&self) -> Result<KeyboardShortcut, String> {
        let key = Key::from_name(&self.key).ok_or_else(|| format!("Unknown key: {}", self.key))?;
        let modifiers = match self.modifier {
            Modifier::Command
                if key.name().len() == 1 && key.name().as_bytes()[0].is_ascii_alphanumeric() =>
            {
                if matches!(
                    key,
                    Key::A
                        | Key::C
                        | Key::H
                        | Key::M
                        | Key::Q
                        | Key::S
                        | Key::V
                        | Key::W
                        | Key::X
                        | Key::Y
                        | Key::Z
                ) {
                    return Err(format!(
                        "{} is reserved for editing, saving, or window controls.",
                        key.name()
                    ));
                }
                Modifiers::COMMAND
            }
            Modifier::Alt
                if matches!(
                    key,
                    Key::ArrowLeft | Key::ArrowRight | Key::ArrowUp | Key::ArrowDown
                ) =>
            {
                Modifiers::ALT
            }
            _ => {
                return Err(
                    "Use Ctrl/Cmd with a letter or number, or Alt with an arrow key.".into(),
                )
            }
        };
        Ok(KeyboardShortcut::new(
            Modifiers {
                shift: self.shift,
                ..modifiers
            },
            key,
        ))
    }
}

type Overrides = BTreeMap<Action, Binding>;

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Profiles {
    active: String,
    profiles: BTreeMap<String, Overrides>,
}

impl Default for Profiles {
    fn default() -> Self {
        let active = "Default".to_owned();
        Self {
            profiles: BTreeMap::from([(active.clone(), Overrides::new())]),
            active,
        }
    }
}

#[derive(Deserialize)]
#[serde(untagged)]
enum StoredShortcuts {
    Named(Profiles),
    Legacy(Overrides),
}

#[derive(Default)]
pub struct ShortcutProfile {
    path: Option<PathBuf>,
    settings: Profiles,
    pub notice: Option<String>,
}

impl ShortcutProfile {
    pub fn load(path: Option<PathBuf>) -> Self {
        let Some(file) = &path else {
            return Self {
                notice: Some(
                    "No user settings folder was found. Changes last until you quit.".into(),
                ),
                ..Self::default()
            };
        };
        let mut profile = Self {
            path: path.clone(),
            ..Self::default()
        };
        let read = match std::fs::read(file) {
            Ok(bytes) => serde_json::from_slice(&bytes)
                .map_err(|error| error.to_string())
                .and_then(Self::read_settings),
            Err(error) if error.kind() == io::ErrorKind::NotFound => return profile,
            Err(error) => Err(error.to_string()),
        };
        match read {
            Ok(settings) => profile.settings = settings,
            Err(error) => {
                profile.notice = Some(format!(
                    "Using default shortcuts because {} could not be loaded: {error}",
                    file.display()
                ))
            }
        }
        profile
    }

    fn read_settings(stored: StoredShortcuts) -> Result<Profiles, String> {
        let settings = match stored {
            StoredShortcuts::Named(settings) => settings,
            StoredShortcuts::Legacy(overrides) => {
                let mut settings = Profiles::default();
                settings.profiles.insert(settings.active.clone(), overrides);
                settings
            }
        };
        if !settings.profiles.contains_key(&settings.active) {
            return Err("The active shortcut profile is missing.".into());
        }
        let mut names = std::collections::BTreeSet::new();
        for (name, overrides) in &settings.profiles {
            if profile_name(name)? != name || !names.insert(name.to_lowercase()) {
                return Err("Shortcut profile names must be unique and trimmed.".into());
            }
            Self::validate(overrides)?;
        }
        Ok(settings)
    }

    pub fn active_name(&self) -> &str {
        &self.settings.active
    }

    pub fn names(&self) -> impl Iterator<Item = &str> {
        self.settings.profiles.keys().map(String::as_str)
    }

    pub fn create_profile(&mut self, name: &str) -> Result<(), String> {
        let name = profile_name(name)?;
        let folded = name.to_lowercase();
        if self
            .names()
            .any(|existing| existing.to_lowercase() == folded)
        {
            return Err(format!("A shortcut profile named {name} already exists."));
        }
        let mut settings = self.settings.clone();
        settings.profiles.insert(name.into(), Overrides::new());
        settings.active = name.into();
        self.replace_settings(settings)
    }

    pub fn select_profile(&mut self, name: &str) -> Result<(), String> {
        if !self.settings.profiles.contains_key(name) {
            return Err(format!("Shortcut profile {name} was not found."));
        }
        let mut settings = self.settings.clone();
        settings.active = name.into();
        self.replace_settings(settings)
    }

    fn active_overrides(&self) -> &Overrides {
        &self.settings.profiles[self.active_name()]
    }

    pub fn shortcut(&self, command: &Command) -> Option<KeyboardShortcut> {
        Self::effective(self.active_overrides(), command)
    }

    pub fn binding(&self, action: Action) -> Option<KeyboardShortcut> {
        self.shortcut(COMMANDS.iter().find(|command| command.action == action)?)
    }

    fn effective(overrides: &Overrides, command: &Command) -> Option<KeyboardShortcut> {
        overrides
            .get(&command.action)
            .and_then(|binding| binding.shortcut().ok())
            .or(command.shortcut)
    }

    fn validate(overrides: &Overrides) -> Result<(), String> {
        for binding in overrides.values() {
            binding.shortcut()?;
        }
        for (index, command) in COMMANDS.iter().enumerate() {
            if let Some(shortcut) = Self::effective(overrides, command) {
                for other in &COMMANDS[..index] {
                    if Self::effective(overrides, other) == Some(shortcut) {
                        return Err(format!(
                            "Shortcut conflict: {} and {} use the same keys.",
                            other.title, command.title
                        ));
                    }
                }
            }
        }
        Ok(())
    }

    pub fn rebind(&mut self, action: Action, key: Key, modifiers: Modifiers) -> Result<(), String> {
        let mut overrides = self.active_overrides().clone();
        overrides.insert(action, Binding::capture(key, modifiers)?);
        self.replace(overrides)
    }

    pub fn is_custom(&self, action: Action) -> bool {
        self.active_overrides().contains_key(&action)
    }

    pub fn has_changes(&self) -> bool {
        !self.active_overrides().is_empty() || self.notice.is_some() && self.path.is_some()
    }

    pub fn reset(&mut self, action: Action) -> Result<(), String> {
        let mut overrides = self.active_overrides().clone();
        overrides.remove(&action);
        self.replace(overrides)
    }

    pub fn reset_all(&mut self) -> Result<(), String> {
        self.replace(BTreeMap::new())
    }

    fn replace(&mut self, overrides: Overrides) -> Result<(), String> {
        Self::validate(&overrides)?;
        let mut settings = self.settings.clone();
        settings.profiles.insert(settings.active.clone(), overrides);
        self.replace_settings(settings)
    }

    fn replace_settings(&mut self, settings: Profiles) -> Result<(), String> {
        if let Some(file) = &self.path {
            save(file, &settings).map_err(|error| {
                format!("Could not save shortcuts to {}: {error}", file.display())
            })?;
            self.notice = None;
        }
        self.settings = settings;
        Ok(())
    }
}

fn profile_name(value: &str) -> Result<&str, String> {
    let name = value.trim();
    if name.is_empty() || name.chars().count() > 40 || name.chars().any(char::is_control) {
        return Err(
            "Use 1 to 40 characters without control characters for the profile name.".into(),
        );
    }
    Ok(name)
}

fn save(file: &Path, settings: &Profiles) -> io::Result<()> {
    let dir = file
        .parent()
        .filter(|dir| !dir.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    std::fs::create_dir_all(dir)?;
    let mut temporary = tempfile::NamedTempFile::new_in(dir)?;
    serde_json::to_writer_pretty(&mut temporary, settings)?;
    temporary.write_all(b"\n")?;
    temporary.as_file().sync_all()?;
    temporary.persist(file).map_err(|error| error.error)?;
    Ok(())
}

pub fn config_path() -> Option<PathBuf> {
    fn absolute(name: &str) -> Option<PathBuf> {
        std::env::var_os(name)
            .map(PathBuf::from)
            .filter(|path| path.is_absolute())
    }
    let base = if cfg!(target_os = "windows") {
        absolute("APPDATA")
    } else if cfg!(target_os = "macos") {
        absolute("HOME").map(|path| path.join("Library/Application Support"))
    } else {
        absolute("XDG_CONFIG_HOME").or_else(|| absolute("HOME").map(|path| path.join(".config")))
    };
    Some(base?.join("VisionStudio").join("shortcuts.json"))
}

#[cfg(test)]
mod tests {
    use super::*;

    const LINUX_CTRL: Modifiers = Modifiers {
        ctrl: true,
        ..Modifiers::COMMAND
    };
    const MAC_CMD: Modifiers = Modifiers {
        mac_cmd: true,
        ..Modifiers::COMMAND
    };
    const PALETTE: Action = Action::OpenPalette;
    const WORKSPACE: Action = Action::OpenWorkspace;

    #[test]
    fn detects_default_and_custom_collisions_without_changing_profile() {
        let mut profile = ShortcutProfile::default();
        let error = profile.rebind(PALETTE, Key::O, LINUX_CTRL).unwrap_err();
        assert!(error.contains("Command palette") && error.contains("Open workspace folder"));
        assert_eq!(profile.binding(PALETTE).unwrap().logical_key, Key::K);
        profile.rebind(WORKSPACE, Key::I, MAC_CMD).unwrap();
        assert!(profile.rebind(PALETTE, Key::I, LINUX_CTRL).is_err());
        profile.rebind(PALETTE, Key::O, LINUX_CTRL).unwrap();
        assert!(profile.reset(WORKSPACE).is_err());
        assert_eq!(profile.binding(WORKSPACE).unwrap().logical_key, Key::I);
        profile.reset_all().unwrap();
        assert_eq!(profile.binding(PALETTE).unwrap().logical_key, Key::K);
        assert_eq!(profile.binding(WORKSPACE).unwrap().logical_key, Key::O);
    }

    #[test]
    fn accepts_portable_chords_without_taking_text_or_system_keys() {
        let mut profile = ShortcutProfile::default();
        for (key, modifiers) in [
            (Key::I, Modifiers::NONE),
            (Key::I, Modifiers::ALT | LINUX_CTRL),
            (Key::I, MAC_CMD | LINUX_CTRL),
            (Key::V, LINUX_CTRL),
            (Key::Q, MAC_CMD),
            (Key::I, Modifiers::ALT),
            (Key::Escape, LINUX_CTRL),
        ] {
            assert!(
                profile.rebind(PALETTE, key, modifiers).is_err(),
                "{key:?} {modifiers:?}"
            );
        }
        profile
            .rebind(PALETTE, Key::Num1, LINUX_CTRL | Modifiers::SHIFT)
            .unwrap();
        assert_eq!(
            profile.binding(PALETTE),
            Some(KeyboardShortcut::new(
                Modifiers::COMMAND | Modifiers::SHIFT,
                Key::Num1
            ))
        );
        profile
            .rebind(PALETTE, Key::ArrowLeft, Modifiers::ALT | Modifiers::SHIFT)
            .unwrap();
        assert_eq!(
            profile.binding(PALETTE),
            Some(KeyboardShortcut::new(
                Modifiers::ALT | Modifiers::SHIFT,
                Key::ArrowLeft
            ))
        );
    }

    #[test]
    fn saves_and_reopens_overrides_and_restores_unassigned_defaults() -> io::Result<()> {
        let dir = tempfile::tempdir()?;
        let file = dir.path().join("settings").join("shortcuts.json");
        let mut profile = ShortcutProfile::load(Some(file.clone()));
        assert!(!file.exists());
        let toggle = Action::ToggleAnnotations;
        assert_eq!(profile.binding(toggle), None);
        profile.rebind(toggle, Key::I, MAC_CMD).unwrap();
        let saved = std::fs::read(&file)?;
        assert!(profile.rebind(PALETTE, Key::I, LINUX_CTRL).is_err());
        assert_eq!(std::fs::read(&file)?, saved);
        let mut reopened = ShortcutProfile::load(Some(file.clone()));
        assert_eq!(
            reopened.binding(toggle),
            Some(KeyboardShortcut::new(Modifiers::COMMAND, Key::I))
        );
        reopened.reset(toggle).unwrap();
        assert_eq!(ShortcutProfile::load(Some(file)).binding(toggle), None);
        Ok(())
    }

    #[test]
    fn named_profiles_preserve_legacy_overrides_and_isolate_layouts() -> io::Result<()> {
        let dir = tempfile::tempdir()?;
        let file = dir.path().join("shortcuts.json");
        let original = r#"{"open_palette":{"key":"I","modifier":"command","shift":false}}"#;
        std::fs::write(&file, original)?;
        let mut profile = ShortcutProfile::load(Some(file.clone()));
        assert_eq!(profile.active_name(), "Default");
        assert_eq!(profile.binding(PALETTE).unwrap().logical_key, Key::I);
        assert_eq!(std::fs::read_to_string(&file)?, original);
        for name in ["default", " ", "Bad\tname", &"a".repeat(41)] {
            assert!(profile.create_profile(name).is_err(), "{name:?}");
        }

        profile.create_profile(" AZERTY ").unwrap();
        assert_eq!(profile.active_name(), "AZERTY");
        assert_eq!(profile.binding(PALETTE).unwrap().logical_key, Key::K);
        profile.rebind(PALETTE, Key::G, LINUX_CTRL).unwrap();
        let mut reopened = ShortcutProfile::load(Some(file));
        assert_eq!(reopened.active_name(), "AZERTY");
        assert_eq!(reopened.binding(PALETTE).unwrap().logical_key, Key::G);
        reopened.reset_all().unwrap();
        assert_eq!(reopened.binding(PALETTE).unwrap().logical_key, Key::K);
        reopened.select_profile("Default").unwrap();
        assert_eq!(reopened.binding(PALETTE).unwrap().logical_key, Key::I);
        assert!(reopened.select_profile("missing").is_err());
        Ok(())
    }

    #[test]
    fn failed_profile_switches_and_creates_keep_the_active_settings() -> io::Result<()> {
        let dir = tempfile::tempdir()?;
        let file = dir.path().join("shortcuts.json");
        let mut profile = ShortcutProfile::load(Some(file.clone()));
        profile.create_profile("AZERTY").unwrap();
        std::fs::remove_file(&file)?;
        std::fs::create_dir(&file)?;
        assert!(profile.select_profile("Default").is_err());
        assert!(profile.create_profile("DVORAK").is_err());
        assert_eq!(profile.active_name(), "AZERTY");
        assert_eq!(profile.names().collect::<Vec<_>>(), ["AZERTY", "Default"]);
        Ok(())
    }

    #[test]
    fn invalid_profiles_recover_and_failed_saves_keep_active_bindings() -> io::Result<()> {
        let dir = tempfile::tempdir()?;
        let file = dir.path().join("shortcuts.json");
        for contents in [
            "invalid json",
            r#"{"active":"Missing","profiles":{"Default":{}}}"#,
            r#"{"active":"Default","profiles":{"Default":{},"default":{}}}"#,
            r#"{"active":"Default","profiles":{"Default":{},"AZERTY":{"open_palette":{"key":"O","modifier":"command","shift":false}}}}"#,
            r#"{"open_palette":{"key":"O","modifier":"command","shift":false}}"#,
            r#"{"open_palette":{"key":"Q","modifier":"command","shift":false}}"#,
            r#"{"open_palette":{"key":"NotAKey","modifier":"command","shift":false}}"#,
        ] {
            std::fs::write(&file, contents)?;
            let profile = ShortcutProfile::load(Some(file.clone()));
            assert!(profile.notice.is_some());
            assert_eq!(profile.binding(PALETTE).unwrap().logical_key, Key::K);
            assert_eq!(std::fs::read_to_string(&file)?, contents);
        }
        let mut profile = ShortcutProfile::load(Some(file.clone()));
        profile.reset_all().unwrap();
        assert!(ShortcutProfile::load(Some(file.clone())).notice.is_none());
        std::fs::remove_file(&file)?;
        std::fs::create_dir(&file)?;
        assert!(profile
            .rebind(PALETTE, Key::I, LINUX_CTRL)
            .unwrap_err()
            .contains("Could not save"));
        assert_eq!(profile.binding(PALETTE).unwrap().logical_key, Key::K);
        Ok(())
    }
}
