//! Which personal skill folders an agent reads, in precedence order.
//!
//! Claude Code: `$CLAUDE_CONFIG_DIR/skills` or `~/.claude/skills`.
//! Codex: `~/.agents/skills`, then `$CODEX_HOME/skills` or
//! `~/.codex/skills`.
//! "Home" is `$HOME`, falling back to `$USERPROFILE`. Folder names
//! may repeat across roots (each root's folder is distinct and both
//! are enumerated, root-qualified); when two folders are enabled
//! under the same identity name, that name is excluded from
//! suggestions rather than resolved by root order.
//!
//! Project folders are deliberately not read: a cloned repository must
//! never be able to get its shipped skills suggested (or approved).

use std::ffi::OsString;
use std::path::{Component, Path, PathBuf};

/// Maximum total skill folders considered for one agent.
pub const MAX_FOLDERS: usize = 128;

/// Skill folders for `agent`, using the real process environment. Returns
/// an empty list for an unknown agent.
#[must_use]
pub fn skill_folders(agent: &str) -> Vec<PathBuf> {
    skill_folders_with(agent, &|key| std::env::var_os(key))
}

/// Same as [`skill_folders`] but with an injectable environment lookup, for
/// tests. Values that are empty or relative count as unset.
#[must_use]
pub fn skill_folders_with<F: Fn(&str) -> Option<OsString>>(agent: &str, env: &F) -> Vec<PathBuf> {
    // Relative env values are ignored (treated as unset): joining
    // them to the hook's cwd would let a project checkout steer the
    // picker into its own .claude/skills or .agents/skills folders.
    let env_path = |key: &str| -> Option<PathBuf> {
        env(key)
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
    };
    let home = env_path("HOME").or_else(|| env_path("USERPROFILE"));
    let mut folders: Vec<PathBuf> = Vec::new();
    let push = |path: PathBuf, folders: &mut Vec<PathBuf>| {
        let path = normalize(&path);
        if !folders.contains(&path) && folders.len() < MAX_FOLDERS {
            folders.push(path);
        }
    };
    match agent {
        "claude-code" => {
            if let Some(config_dir) = env_path("CLAUDE_CONFIG_DIR") {
                push(config_dir.join("skills"), &mut folders);
            } else if let Some(home) = &home {
                push(home.join(".claude").join("skills"), &mut folders);
            }
        }
        "codex" => {
            if let Some(home) = &home {
                push(home.join(".agents").join("skills"), &mut folders);
            }
            if let Some(codex_home) = env_path("CODEX_HOME") {
                push(codex_home.join("skills"), &mut folders);
            } else if let Some(home) = &home {
                push(home.join(".codex").join("skills"), &mut folders);
            }
        }
        _ => {}
    }
    folders
}

/// The user's home directory for this process: `$HOME`, else
/// `$USERPROFILE`.
#[must_use]
pub fn home_dir() -> Option<PathBuf> {
    home_dir_with(&|key| std::env::var_os(key))
}

#[must_use]
pub fn home_dir_with<F: Fn(&str) -> Option<OsString>>(env: &F) -> Option<PathBuf> {
    // A relative HOME/USERPROFILE is ignored rather than joined to
    // the hook's cwd (see skill_folders_with).
    let absolute = |key: &str| {
        env(key)
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
    };
    absolute("HOME").or_else(|| absolute("USERPROFILE"))
}

/// Lexical normalization: resolves `.` and `..` without touching the file
/// system (so it never follows a symlink or fails on a missing path).
fn normalize(path: &Path) -> PathBuf {
    if path.is_absolute() {
        normalize_absolute(path)
    } else {
        let base = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
        normalize_absolute(&base.join(path))
    }
}

pub(crate) fn normalize_absolute(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for component in path.components() {
        match component {
            Component::Prefix(prefix) => out.push(prefix.as_os_str()),
            Component::RootDir => out.push(Path::new("/")),
            Component::CurDir => {}
            Component::ParentDir => {
                let has_normal = out.components().any(|c| matches!(c, Component::Normal(_)));
                if has_normal {
                    out.pop();
                }
            }
            Component::Normal(part) => out.push(part),
        }
    }
    out
}

/// Creates `path` (and parents) as a private directory (0700 on Unix)
/// when missing. Refuses a symlinked path. Shared by the session log and
/// the index writer, which both live under `picker/`.
pub(crate) fn ensure_private_dir(path: &Path) -> bool {
    let is_symlink = std::fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink());
    if is_symlink {
        return false;
    }
    if path.is_dir() {
        return true;
    }
    let mut builder = std::fs::DirBuilder::new();
    #[cfg(unix)]
    {
        use std::os::unix::fs::DirBuilderExt;
        builder.mode(0o700);
    }
    if builder.recursive(true).create(path).is_err() {
        return false;
    }
    path.is_dir() && !std::fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink())
}

/// The stored form of a path: components joined with `/`, UTF-8. Returns
/// `None` for a path that is not valid UTF-8; the scanner skips such a
/// skill rather than guessing an encoding.
#[must_use]
pub fn stored_path(path: &Path) -> Option<String> {
    let mut parts: Vec<String> = Vec::new();
    let mut rooted = false;
    for component in path.components() {
        match component {
            Component::Prefix(prefix) => {
                parts.push(prefix.as_os_str().to_str()?.to_owned());
            }
            Component::RootDir => rooted = true,
            Component::CurDir => {}
            Component::ParentDir => parts.push("..".to_owned()),
            Component::Normal(part) => parts.push(part.to_str()?.to_owned()),
        }
    }
    let joined = parts.join("/");
    if rooted {
        if joined.is_empty() {
            Some("/".to_owned())
        } else {
            Some(format!("/{joined}"))
        }
    } else {
        Some(joined)
    }
}

/// Inverse of [`stored_path`] for the paths the index stores: splits on
/// `/` and pushes each non-empty component.
#[must_use]
pub fn path_from_stored(stored: &str) -> PathBuf {
    let mut out = if stored.starts_with('/') {
        PathBuf::from("/")
    } else {
        PathBuf::new()
    };
    for part in stored.split('/') {
        if !part.is_empty() {
            out.push(part);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    fn env_from(pairs: &[(&str, &str)]) -> impl Fn(&str) -> Option<OsString> {
        let map: HashMap<String, OsString> = pairs
            .iter()
            .map(|(k, v)| ((*k).to_owned(), OsString::from(*v)))
            .collect();
        move |key| map.get(key).cloned()
    }

    /// An absolute path on this platform: Windows needs a drive letter.
    #[cfg(windows)]
    macro_rules! abs {
        ($path:literal) => {
            concat!("C:", $path)
        };
    }
    #[cfg(not(windows))]
    macro_rules! abs {
        ($path:literal) => {
            $path
        };
    }

    #[test]
    fn claude_home_and_config_dir() {
        let env = env_from(&[("HOME", abs!("/home/u"))]);
        assert_eq!(
            skill_folders_with("claude-code", &env),
            vec![PathBuf::from(abs!("/home/u/.claude/skills"))]
        );
        let env = env_from(&[
            ("HOME", abs!("/home/u")),
            ("CLAUDE_CONFIG_DIR", abs!("/cfg/claude")),
        ]);
        assert_eq!(
            skill_folders_with("claude-code", &env),
            vec![PathBuf::from(abs!("/cfg/claude/skills"))]
        );
        // An empty CLAUDE_CONFIG_DIR counts as unset.
        let env = env_from(&[("HOME", abs!("/home/u")), ("CLAUDE_CONFIG_DIR", "")]);
        assert_eq!(
            skill_folders_with("claude-code", &env),
            vec![PathBuf::from(abs!("/home/u/.claude/skills"))]
        );
    }

    #[test]
    fn codex_order_and_fallbacks() {
        let env = env_from(&[("HOME", abs!("/home/u"))]);
        assert_eq!(
            skill_folders_with("codex", &env),
            vec![
                PathBuf::from(abs!("/home/u/.agents/skills")),
                PathBuf::from(abs!("/home/u/.codex/skills")),
            ]
        );
        let env = env_from(&[
            ("HOME", abs!("/home/u")),
            ("CODEX_HOME", abs!("/cfg/codex")),
        ]);
        assert_eq!(
            skill_folders_with("codex", &env),
            vec![
                PathBuf::from(abs!("/home/u/.agents/skills")),
                PathBuf::from(abs!("/cfg/codex/skills")),
            ]
        );
    }

    #[test]
    fn home_falls_back_to_userprofile() {
        // Absolute on this platform (a Windows-style relative path is
        // ignored here, as relative env values are unset by design).
        #[cfg(windows)]
        let userprofile = r"C:\Users\u";
        #[cfg(not(windows))]
        let userprofile = "/Users/u";
        let pairs = [("USERPROFILE", userprofile)];
        let env = env_from(&pairs);
        let folders = skill_folders_with("claude-code", &env);
        assert_eq!(folders.len(), 1);
        assert!(folders[0].to_string_lossy().contains(".claude"));
        // Nothing set: no folders, no panic (HOME unset is a normal case).
        let env = env_from(&[]);
        assert_eq!(skill_folders_with("claude-code", &env).len(), 0);
        assert_eq!(skill_folders_with("codex", &env).len(), 0);
    }

    #[test]
    fn relative_env_values_are_ignored() {
        // A relative CLAUDE_CONFIG_DIR/HOME must not resolve against
        // the hook's cwd (project-steered skill folders).
        let env = env_from(&[("HOME", "relative-home"), ("CLAUDE_CONFIG_DIR", ".claude")]);
        assert_eq!(skill_folders_with("claude-code", &env).len(), 0);
        assert_eq!(skill_folders_with("codex", &env).len(), 0);
        // Absolute USERPROFILE still rescues a relative HOME.
        let env = env_from(&[("HOME", "relative-home"), ("USERPROFILE", abs!("/profile"))]);
        assert_eq!(
            skill_folders_with("claude-code", &env),
            vec![PathBuf::from(abs!("/profile/.claude/skills"))]
        );
        // Relative CLAUDE_CONFIG_DIR falls back to the home default.
        let env = env_from(&[("HOME", abs!("/home/u")), ("CLAUDE_CONFIG_DIR", ".claude")]);
        assert_eq!(
            skill_folders_with("claude-code", &env),
            vec![PathBuf::from(abs!("/home/u/.claude/skills"))]
        );
    }

    #[test]
    fn unknown_agent_is_empty_and_duplicates_collapse() {
        let env = env_from(&[
            ("HOME", abs!("/home/u")),
            ("CODEX_HOME", abs!("/home/u/.agents")),
        ]);
        assert_eq!(skill_folders_with("gemini", &env).len(), 0);
        // CODEX_HOME == ~/.agents, so its skills folder duplicates the first.
        assert_eq!(
            skill_folders_with("codex", &env),
            vec![PathBuf::from(abs!("/home/u/.agents/skills"))]
        );
    }

    #[test]
    fn stored_path_round_trip() {
        let path = PathBuf::from("/home/u/my skills/skills/pdf/SKILL.md");
        let stored = stored_path(&path).expect("stored");
        assert_eq!(stored, "/home/u/my skills/skills/pdf/SKILL.md");
        assert_eq!(path_from_stored(&stored), path);
        assert_eq!(stored_path(Path::new("/")), Some("/".to_owned()));
    }
}
