use vision_studio_engine::{
    cvat::{canonical_server_url, validate_access_token},
    Result,
};
use zeroize::Zeroizing;

pub enum CredentialAction {
    Load,
    Save(Zeroizing<String>),
    Forget,
}

pub enum CredentialResult {
    Loaded(Zeroizing<String>),
    Saved,
    Forgotten,
}

pub fn execute(server: &str, action: CredentialAction) -> Result<CredentialResult> {
    let server = canonical_server_url(server)?;
    platform::execute(&server, action)
}

#[cfg(any(target_os = "linux", target_os = "macos", target_os = "windows"))]
mod platform {
    use super::*;
    use keyring::{Entry, Error};

    const SERVICE: &str = "VisionStudio CVAT";
    static STORE_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

    pub fn execute(server: &str, action: CredentialAction) -> Result<CredentialResult> {
        let _guard = STORE_LOCK
            .lock()
            .map_err(|_| "The OS credential store is busy. Try again.")?;
        let entry = Entry::new(SERVICE, server).map_err(store_error)?;
        apply(&entry, action)
    }

    fn apply(entry: &Entry, action: CredentialAction) -> Result<CredentialResult> {
        match action {
            CredentialAction::Load => {
                let token = Zeroizing::new(entry.get_password().map_err(store_error)?);
                validate_access_token(&token)?;
                Ok(CredentialResult::Loaded(token))
            }
            CredentialAction::Save(token) => {
                let token = validate_access_token(&token)?;
                entry.set_password(token).map_err(store_error)?;
                Ok(CredentialResult::Saved)
            }
            CredentialAction::Forget => {
                entry.delete_credential().map_err(store_error)?;
                Ok(CredentialResult::Forgotten)
            }
        }
    }

    fn store_error(error: Error) -> &'static str {
        match error {
            Error::NoEntry => "No token is saved for this CVAT server.",
            Error::NoStorageAccess(_) => "Unlock your OS credential store and try again.",
            Error::Ambiguous(_) => "The OS credential store has multiple entries for this CVAT server. Resolve them in your credential manager.",
            _ => "Could not access the OS credential store. Check that it is available and unlocked.",
        }
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn credentials_can_be_saved_replaced_loaded_and_deleted() -> Result<()> {
            let entry =
                Entry::new_with_credential(Box::new(keyring::mock::MockCredential::default()));
            assert!(apply(&entry, CredentialAction::Load)
                .err()
                .unwrap()
                .to_string()
                .contains("No token"));
            assert!(apply(
                &entry,
                CredentialAction::Save(Zeroizing::new("bad token".into()))
            )
            .is_err());
            for token in ["fixture-first", "fixture-replacement"] {
                assert!(matches!(
                    apply(
                        &entry,
                        CredentialAction::Save(Zeroizing::new(format!(" {token} ")))
                    )?,
                    CredentialResult::Saved
                ));
                assert!(
                    matches!(apply(&entry, CredentialAction::Load)?, CredentialResult::Loaded(value) if value.as_str() == token)
                );
            }
            assert!(matches!(
                apply(&entry, CredentialAction::Forget)?,
                CredentialResult::Forgotten
            ));
            assert!(apply(&entry, CredentialAction::Load).is_err());
            Ok(())
        }

        #[cfg(target_os = "linux")]
        #[test]
        #[ignore = "requires a disposable and unlocked Secret Service session"]
        fn linux_secret_service_persists_tokens_per_server() -> Result<()> {
            use crate::cvat_credentials::execute as run_action;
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
            let other = format!("https://other-{suffix}.example.test/cvat");
            run_action(
                &server,
                CredentialAction::Save(Zeroizing::new("fixture-token".into())),
            )?;
            assert_eq!(
                canonical_server_url(&server)?,
                canonical_server_url(&format!("{server}/"))?
            );
            let read = run_action(&format!("{server}/"), CredentialAction::Load);
            let other_result = run_action(&other, CredentialAction::Load);
            run_action(&server, CredentialAction::Forget)
                .map_err(|error| format!("Forget: {error}"))?;
            let read = read.map_err(|error| format!("Load: {error}"))?;
            assert!(
                matches!(read, CredentialResult::Loaded(token) if token.as_str() == "fixture-token")
            );
            assert!(other_result.is_err());
            assert!(run_action(&server, CredentialAction::Load).is_err());
            Ok(())
        }
    }
}

#[cfg(not(any(target_os = "linux", target_os = "macos", target_os = "windows")))]
mod platform {
    use super::*;

    pub fn execute(_server: &str, _action: CredentialAction) -> Result<CredentialResult> {
        Err("OS credential storage is unavailable on this platform.".into())
    }
}
