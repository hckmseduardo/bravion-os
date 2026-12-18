//! Amazing Chat uses the publisher's signed repository and Flatpak's own exports.
use std::{fs::File, path::Path, process::Command};

pub const APP_ID: &str = "tools.amazingai.Chat";
const REMOTE: &str = "amazing-chat";
const REPOSITORY_URL: &str = "https://api.chat.app.amazing-ai.tools/downloads/desktop/linux/";
const DESCRIPTORS: &str = "/usr/share/bravion/flatpak";
const FLATPAK: &str = "/usr/bin/flatpak";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Scope {
    User,
    System,
}

impl Scope {
    fn flag(self) -> &'static str {
        match self {
            Self::User => "--user",
            Self::System => "--system",
        }
    }
}

fn app_ref() -> String {
    format!("app/{APP_ID}/{}/stable", std::env::consts::ARCH)
}

fn installation(binary: &Path) -> Option<Scope> {
    let reference = app_ref();
    [Scope::User, Scope::System].into_iter().find(|scope| {
        Command::new(binary)
            .args(["info", scope.flag(), "--show-ref", &reference])
            .output()
            .is_ok_and(|output| {
                output.status.success()
                    && String::from_utf8_lossy(&output.stdout).trim() == reference
            })
    })
}

pub fn installed() -> bool {
    installation(Path::new(FLATPAK)).is_some()
}

fn launch_with(binary: &Path) -> Result<Command, String> {
    let scope =
        installation(binary).ok_or("Amazing Chat is not installed. Choose Install first.")?;
    let mut command = Command::new(binary);
    command.args(["run", scope.flag(), &app_ref()]);
    Ok(command)
}

pub fn launch_command() -> Result<Command, String> {
    launch_with(Path::new(FLATPAK))
}

fn install_with(binary: &Path, descriptors: &Path, log: &File) -> Result<(), String> {
    // Reuse installations made in COSMIC Store, including system installations.
    if installation(binary).is_some() {
        return Ok(());
    }
    for remote in ["flathub", REMOTE] {
        crate::core::run(
            Command::new(binary)
                .args(["remote-add", "--user", "--if-not-exists", remote])
                .arg(descriptors.join(format!("{remote}.flatpakrepo"))),
            log,
        )?;
    }
    // Preserve an existing remote, but refuse to install from a name collision.
    let remotes = Command::new(binary)
        .args(["remotes", "--user", "--columns=name,url"])
        .output()
        .map_err(|e| e.to_string())?;
    let trusted = remotes.status.success()
        && String::from_utf8_lossy(&remotes.stdout)
            .lines()
            .any(|line| {
                line.split_once('\t').is_some_and(|(name, url)| {
                    name == REMOTE
                        && url.trim_end_matches('/') == REPOSITORY_URL.trim_end_matches('/')
                })
            });
    if !trusted {
        return Err("The amazing-chat source does not use the official repository. Review software sources in COSMIC Store and retry.".into());
    }
    crate::core::run(
        Command::new(binary).args([
            "install",
            "--user",
            "--noninteractive",
            "--assumeyes",
            REMOTE,
            &app_ref(),
        ]),
        log,
    )?;
    if installation(binary).is_none() {
        return Err(
            "Flatpak finished without installing Amazing Chat. Check the log and retry.".into(),
        );
    }
    Ok(())
}

pub fn install(log: &File) -> Result<(), String> {
    install_with(Path::new(FLATPAK), Path::new(DESCRIPTORS), log)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        fs,
        os::unix::fs::PermissionsExt,
        path::PathBuf,
        sync::atomic::{AtomicUsize, Ordering},
    };

    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            static NEXT: AtomicUsize = AtomicUsize::new(0);
            let root = std::env::temp_dir().join(format!(
                "bravion-flatpak-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir(&root).unwrap();
            let binary = root.join("flatpak");
            fs::write(
                &binary,
                r#"#!/bin/sh
dir=$(dirname "$0")
printf '%s|' "$@" >> "$dir/calls"
printf '\n' >> "$dir/calls"
case "$1" in
 info) test -f "$dir/$2-installed" || exit 1; printf '%s\n' "$4" ;;
 remote-add) test ! -f "$dir/fail" || exit 23 ;;
 remotes)
  if test -f "$dir/conflict"; then
   printf 'amazing-chat\thttps://example.invalid/repo/\n'
  else
   printf 'amazing-chat\thttps://api.chat.app.amazing-ai.tools/downloads/desktop/linux/\n'
  fi ;;
 install) touch "$dir/--user-installed" ;;
esac
"#,
            )
            .unwrap();
            fs::set_permissions(&binary, fs::Permissions::from_mode(0o755)).unwrap();
            Self(root)
        }
        fn binary(&self) -> PathBuf {
            self.0.join("flatpak")
        }
        fn mark(&self, name: &str) {
            fs::write(self.0.join(name), "").unwrap();
        }
        fn calls(&self) -> String {
            fs::read_to_string(self.0.join("calls")).unwrap()
        }
        fn install(&self) -> Result<(), String> {
            install_with(
                &self.binary(),
                &self.0,
                &File::create(self.0.join("log")).unwrap(),
            )
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn cosmic_installations_are_reused_and_launched_in_their_scope() {
        let f = Fixture::new();
        assert!(launch_with(&f.binary()).is_err());
        f.mark("--system-installed");
        f.install().unwrap();
        let command = launch_with(&f.binary()).unwrap();
        let args: Vec<_> = command
            .get_args()
            .map(|s| s.to_string_lossy().into_owned())
            .collect();
        assert_eq!(args, ["run", "--system", &app_ref()]);
        assert!(!f.calls().contains("remote-add|"));
        assert!(!f.calls().contains("install|"));
        f.mark("--user-installed");
        assert_eq!(installation(&f.binary()), Some(Scope::User));
    }

    #[test]
    fn fresh_install_adds_signed_sources_and_uses_the_native_stable_ref() {
        let f = Fixture::new();
        f.install().unwrap();
        assert_eq!(installation(&f.binary()), Some(Scope::User));
        let calls = f.calls();
        assert!(calls.contains("remote-add|--user|--if-not-exists|flathub|"));
        assert!(calls.contains("remote-add|--user|--if-not-exists|amazing-chat|"));
        assert!(calls.contains(&format!(
            "install|--user|--noninteractive|--assumeyes|amazing-chat|{}|",
            app_ref()
        )));
        assert!(!calls.contains("--no-gpg-verify"));
    }

    #[test]
    fn source_failure_can_be_retried_without_reporting_a_false_install() {
        let f = Fixture::new();
        f.mark("fail");
        assert!(f.install().is_err());
        assert_eq!(installation(&f.binary()), None);
        assert!(!f.calls().contains("install|"));
        fs::remove_file(f.0.join("fail")).unwrap();
        f.install().unwrap();
        assert_eq!(installation(&f.binary()), Some(Scope::User));
    }

    #[test]
    fn existing_source_name_collision_is_preserved_and_rejected() {
        let f = Fixture::new();
        f.mark("conflict");
        assert!(f.install().unwrap_err().contains("official repository"));
        assert!(!f.calls().contains("install|"));
    }
}
