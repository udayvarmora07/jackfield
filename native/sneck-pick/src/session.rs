//! The per-session-and-subagent suggestion log: `sessions/HASH`, one line
//! per suggestion, `epoch<TAB>skill`. It holds no prompt text.
//!
//! The file name is a 128-bit non-cryptographic hash (two FNV-1a 64-bit
//! passes with different seeds and a splitmix64 finalizer each) of the
//! agent, session id and agent (subagent) id, length-prefixed so field
//! boundaries cannot collide. Any id is accepted and none becomes a path,
//! so a hostile session id cannot traverse anywhere. A collision would
//! only merge two sessions' logs, which at worst suppresses a suggestion
//! for two hours.
//!
//! The repeat rule is time-based: a skill suggested to the same session
//! and subagent within the last two hours is not suggested again. (A
//! compacted session can lose the earlier suggestion from its context;
//! the time window is the contract.)
//!
//! Symlinked directories or session files are not followed. On
//! Linux the sessions directory is opened once with
//! `O_NOFOLLOW|O_DIRECTORY` and session files are opened relative
//! to that handle via `/proc/self/fd/N/<name>` (the std-only
//! stand-in for `openat`). On macOS and Windows that approach does
//! not work (`/dev/fd/<fd>/<name>` is not traversable on Darwin;
//! std cannot open a directory on Windows without
//! `FILE_FLAG_BACKUP_SEMANTICS`), so those platforms open the
//! plain joined path behind `symlink_metadata` checks — on Windows
//! including reparse points (`FILE_ATTRIBUTE_REPARSE_POINT`), not
//! just symlinks — plus `O_NOFOLLOW` on Unix. Residual (accepted,
//! same-user threat model): on macOS/Windows a process that can
//! swap the sessions directory between the check and the open can
//! still redirect one append/read; Linux's directory-handle opens
//! close that race, and there is no safe std-only equivalent on the
//! other platforms without a complex redesign. Cleanup is the safe
//! default everywhere: it re-checks the directory is not a link
//! (non-Linux) or goes through the verified handle (Linux) and
//! never follows symlinked entries. New directories are
//! 0700 and session
//! files 0600 on Unix. A suggestion is appended as one line in a single
//! write in append mode, so concurrent runs cannot interleave line
//! bytes. Creating a new session file removes session files older than
//! 30 days, examining at most a bounded number of directory entries.
//! Every failure is silent.

use std::fs::{File, OpenOptions};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::SystemTime;

use crate::index::valid_skill_name;

/// Largest session log read, in bytes. Real logs are far smaller (one
/// short line per suggestion); lines past this cap are ignored.
pub const MAX_SESSION_BYTES: usize = 4 * 1024 * 1024;
/// A skill is not repeated to the same session and subagent within this
/// window, in seconds (two hours).
pub const REPEAT_WINDOW_SECS: i64 = 2 * 60 * 60;
/// Session files older than this are removed when a new one is created.
pub const MAX_SESSION_AGE_SECS: i64 = 30 * 24 * 60 * 60;
/// Directory entries examined by one cleanup pass at most. The bound is
/// deliberately small: cleanup runs on every new session file, and a
/// session file is created per prompt in the worst case.
pub const MAX_CLEANUP_ENTRIES: usize = 32;

/// The only agents this build serves (for hook dispatch; the hash itself
/// accepts any agent string).
#[must_use]
pub fn valid_agent(agent: &str) -> bool {
    matches!(agent, "claude-code" | "codex")
}

fn mix64(mut value: u64) -> u64 {
    // splitmix64 finalizer
    value ^= value >> 30;
    value = value.wrapping_mul(0xBF58_476D_1CE4_E5B9);
    value ^= value >> 27;
    value = value.wrapping_mul(0x94D0_49BB_1331_11EB);
    value ^= value >> 31;
    value
}

fn fnv1a(bytes: &[u8], seed: u64) -> u64 {
    let mut hash = seed;
    for &b in bytes {
        hash ^= u64::from(b);
        hash = hash.wrapping_mul(0x0000_0100_0000_01B3);
    }
    mix64(hash)
}

/// The session file name for one `(agent, session_id, agent_id)`: 32 hex
/// characters (128 bits). Deterministic across runs and platforms.
#[must_use]
pub fn session_hash(agent: &str, session_id: &str, agent_id: &str) -> String {
    let mut material: Vec<u8> = Vec::new();
    for field in [agent, session_id, agent_id] {
        material.extend_from_slice(&(field.len() as u64).to_le_bytes());
        material.extend_from_slice(field.as_bytes());
        material.push(0xFF);
    }
    let hi = fnv1a(&material, 0xCBF2_9CE4_8422_2325);
    let mut reversed = material.clone();
    reversed.reverse();
    let lo = fnv1a(&reversed, 0x9E37_79B9_7F4A_7C15);
    format!("{hi:016x}{lo:016x}")
}

/// The session file path. Always inside `sessions_dir`: the name is a
/// hash, never derived from the ids as path components.
#[must_use]
pub fn session_path(sessions_dir: &Path, agent: &str, session_id: &str, agent_id: &str) -> PathBuf {
    sessions_dir.join(session_hash(agent, session_id, agent_id))
}

fn is_symlink(path: &Path) -> bool {
    let Ok(metadata) = std::fs::symlink_metadata(path) else {
        return false;
    };
    if metadata.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        // Junctions and other reparse points are not reported as
        // symlinks by file_type; refuse them too.
        use std::os::windows::fs::MetadataExt;
        metadata.file_attributes() & 0x0000_0400 != 0
    }
    #[cfg(not(windows))]
    {
        false
    }
}

fn now_secs() -> i64 {
    crate::index::time_parts(SystemTime::now()).0
}

/// True if `skill` was suggested to this session and subagent at `now`
/// (epoch seconds) within the repeat window. A line with a future epoch
/// (clock moved backwards) counts as recent. Malformed lines are
/// ignored; any trouble reading means false.
#[must_use]
pub fn already_suggested_at(
    sessions_dir: &Path,
    agent: &str,
    session_id: &str,
    agent_id: &str,
    skill: &str,
    now: i64,
) -> bool {
    if !valid_skill_name(skill) {
        return false;
    }
    let name = session_hash(agent, session_id, agent_id);
    let path = sessions_dir.join(&name);
    if is_symlink(sessions_dir) || is_symlink(&path) {
        return false;
    }
    let dir = open_sessions_dir(sessions_dir);
    if cfg!(target_os = "linux") && dir.is_none() {
        return false;
    }
    let Ok(mut file) = open_session_read(dir.as_ref(), sessions_dir, &name) else {
        return false;
    };
    let mut content = Vec::new();
    if std::io::Read::by_ref(&mut file)
        .take(MAX_SESSION_BYTES as u64 + 1)
        .read_to_end(&mut content)
        .is_err()
    {
        return false;
    }
    content.as_slice().split(|b| *b == b'\n').any(|line| {
        let line = line.strip_suffix(b"\r").unwrap_or(line);
        let Some(tab) = line.iter().rposition(|b| *b == b'\t') else {
            return false;
        };
        let (Some(epoch_bytes), Some(name)) = (line.get(..tab), line.get(tab + 1..)) else {
            return false;
        };
        if name != skill.as_bytes() || epoch_bytes.is_empty() {
            return false;
        }
        if !epoch_bytes.iter().all(u8::is_ascii_digit) {
            return false;
        }
        let Ok(epoch_text) = std::str::from_utf8(epoch_bytes) else {
            return false;
        };
        let Ok(epoch) = epoch_text.parse::<i64>() else {
            return false;
        };
        epoch > now || now - epoch < REPEAT_WINDOW_SECS
    })
}

/// [`already_suggested_at`] at the current time.
#[must_use]
pub fn already_suggested(
    sessions_dir: &Path,
    agent: &str,
    session_id: &str,
    agent_id: &str,
    skill: &str,
) -> bool {
    already_suggested_at(sessions_dir, agent, session_id, agent_id, skill, now_secs())
}

fn ensure_sessions_dir(sessions_dir: &Path) -> bool {
    crate::roots::ensure_private_dir(sessions_dir)
}

/// Unix open flags that refuse a symlinked final component. Linux and
/// macOS define different values; other platforms get 0 and rely on the
/// `symlink_metadata` check before opening. On Linux the number also
/// depends on the processor (`arch/*/include/uapi/asm/fcntl.h`): the
/// `x86_64` value means `O_LARGEFILE` on ARM, which follows symlinks.
#[cfg(all(
    target_os = "linux",
    not(any(
        target_arch = "aarch64",
        target_arch = "arm",
        target_arch = "m68k",
        target_arch = "powerpc",
        target_arch = "powerpc64"
    ))
))]
const OPEN_FLAGS_NOFOLLOW: i32 = 0o040_0000;
#[cfg(all(
    target_os = "linux",
    any(
        target_arch = "aarch64",
        target_arch = "arm",
        target_arch = "m68k",
        target_arch = "powerpc",
        target_arch = "powerpc64"
    )
))]
const OPEN_FLAGS_NOFOLLOW: i32 = 0o010_0000;
#[cfg(target_os = "macos")]
const OPEN_FLAGS_NOFOLLOW: i32 = 0x0100;
#[cfg(all(unix, not(any(target_os = "linux", target_os = "macos"))))]
const OPEN_FLAGS_NOFOLLOW: i32 = 0;

/// Linux `O_DIRECTORY`, per processor like `OPEN_FLAGS_NOFOLLOW`. The
/// `x86_64` value means `O_DIRECT` on ARM, which cannot open a folder.
#[cfg(all(
    target_os = "linux",
    not(any(
        target_arch = "aarch64",
        target_arch = "arm",
        target_arch = "m68k",
        target_arch = "powerpc",
        target_arch = "powerpc64"
    ))
))]
const OPEN_FLAGS_DIRECTORY: i32 = 0o020_0000;
#[cfg(all(
    target_os = "linux",
    any(
        target_arch = "aarch64",
        target_arch = "arm",
        target_arch = "m68k",
        target_arch = "powerpc",
        target_arch = "powerpc64"
    )
))]
const OPEN_FLAGS_DIRECTORY: i32 = 0o004_0000;

/// Opens the sessions directory itself, refusing a symlink or a
/// non-directory. Linux only: `O_NOFOLLOW|O_DIRECTORY` handle used
/// for relative opens. Everywhere else returns `None` (callers use
/// the joined path behind the `symlink_metadata` guards): macOS
/// cannot traverse `/dev/fd/<fd>/<name>`, and std cannot open a
/// directory on Windows without `FILE_FLAG_BACKUP_SEMANTICS`.
fn open_sessions_dir(sessions_dir: &Path) -> Option<File> {
    #[cfg(target_os = "linux")]
    {
        let mut options = OpenOptions::new();
        options.read(true);
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.custom_flags(OPEN_FLAGS_NOFOLLOW | OPEN_FLAGS_DIRECTORY);
        }
        let file = options.open(sessions_dir).ok()?;
        if !file.metadata().ok()?.is_dir() {
            return None;
        }
        Some(file)
    }
    #[cfg(not(target_os = "linux"))]
    {
        let _ = sessions_dir;
        None
    }
}

/// The path of session file `name` relative to the opened sessions
/// directory handle. Linux exposes the directory as
/// `/proc/self/fd/N`, so opening `<fd-path>/<name>` resolves `name`
/// inside that exact directory (openat semantics) even if the path
/// is swapped meanwhile. Every other platform (and a missing handle
/// on Linux, which callers treat as failure) uses the plain joined
/// path behind the `symlink_metadata`/`O_NOFOLLOW` guards.
fn session_relative_path(dir: Option<&File>, sessions_dir: &Path, name: &str) -> PathBuf {
    #[cfg(target_os = "linux")]
    let fd_path = dir.map(|d| {
        use std::os::unix::io::AsRawFd;
        format!("/proc/self/fd/{}/{name}", d.as_raw_fd())
    });
    #[cfg(not(target_os = "linux"))]
    let fd_path: Option<String> = {
        let _ = dir;
        None
    };
    match fd_path {
        Some(p) => PathBuf::from(p),
        None => sessions_dir.join(name),
    }
}

fn open_session_read(dir: Option<&File>, sessions_dir: &Path, name: &str) -> std::io::Result<File> {
    open_read_nofollow(&session_relative_path(dir, sessions_dir, name))
}

fn open_session_append(
    dir: Option<&File>,
    sessions_dir: &Path,
    name: &str,
) -> std::io::Result<File> {
    open_append(&session_relative_path(dir, sessions_dir, name))
}

/// Creates a brand-new session file (`O_CREAT|O_EXCL`): success is
/// the atomic proof the file is new (no check-then-act race), and
/// `AlreadyExists` means an earlier prompt created it.
fn open_append_excl(path: &Path) -> std::io::Result<File> {
    let mut options = OpenOptions::new();
    options.write(true).create_new(true).append(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
        if OPEN_FLAGS_NOFOLLOW != 0 {
            options.custom_flags(OPEN_FLAGS_NOFOLLOW);
        }
    }
    options.open(path)
}

fn open_session_append_excl(
    dir: Option<&File>,
    sessions_dir: &Path,
    name: &str,
) -> std::io::Result<File> {
    open_append_excl(&session_relative_path(dir, sessions_dir, name))
}

/// Path to read/list the sessions directory itself: through the
/// verified Linux directory handle when present, else the plain
/// path (callers re-check it is not a link on those platforms).
fn dir_read_path(dir: Option<&File>, sessions_dir: &Path) -> PathBuf {
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::io::AsRawFd;
        if let Some(d) = dir {
            return PathBuf::from(format!("/proc/self/fd/{}", d.as_raw_fd()));
        }
    }
    #[cfg(not(target_os = "linux"))]
    {
        let _ = dir;
    }
    sessions_dir.to_path_buf()
}

fn open_read_nofollow(path: &Path) -> std::io::Result<File> {
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        if OPEN_FLAGS_NOFOLLOW != 0 {
            options.custom_flags(OPEN_FLAGS_NOFOLLOW);
        }
    }
    options.open(path)
}

fn open_append(path: &Path) -> std::io::Result<File> {
    let mut options = OpenOptions::new();
    options.write(true).create(true).append(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
        if OPEN_FLAGS_NOFOLLOW != 0 {
            options.custom_flags(OPEN_FLAGS_NOFOLLOW);
        }
    }
    options.open(path)
}

fn is_session_name(name: &str) -> bool {
    name.len() == 32
        && name
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// Removes session files older than 30 days, examining at most
/// [`MAX_CLEANUP_ENTRIES`] directory entries. Only regular files with a
/// hashed session name are touched; symlinks are never followed.
pub fn cleanup_old_sessions(sessions_dir: &Path) {
    // Only through a verified directory handle (Linux) or after
    // re-checking the directory is not a link (other platforms):
    // a swapped-in symlinked directory must never steer deletes.
    let dir = open_sessions_dir(sessions_dir);
    if cfg!(target_os = "linux") && dir.is_none() {
        return;
    }
    if !cfg!(target_os = "linux") && is_symlink(sessions_dir) {
        return;
    }
    let Ok(read_dir) = std::fs::read_dir(dir_read_path(dir.as_ref(), sessions_dir)) else {
        return;
    };
    let now = now_secs();
    for entry in read_dir.filter_map(Result::ok).take(MAX_CLEANUP_ENTRIES) {
        let name = entry.file_name().to_string_lossy().into_owned();
        if !is_session_name(&name) {
            continue;
        }
        let path = entry.path();
        let Ok(metadata) = std::fs::symlink_metadata(&path) else {
            continue;
        };
        if metadata.file_type().is_symlink() || !metadata.is_file() {
            continue;
        }
        let Some(modified) = metadata.modified().ok() else {
            continue;
        };
        let (secs, _) = crate::index::time_parts(modified);
        if now - secs > MAX_SESSION_AGE_SECS {
            let _ = std::fs::remove_file(&path);
        }
    }
}

/// Appends one suggestion line at `now` (epoch seconds). Best effort:
/// returns false on any problem and never panics. The whole line is
/// written in a single `write_all` on a file opened in append mode, so
/// concurrent appends cannot interleave bytes. When this creates the
/// session file, old session files are cleaned up first (bounded work).
#[must_use]
pub fn record_at(
    sessions_dir: &Path,
    agent: &str,
    session_id: &str,
    agent_id: &str,
    skill: &str,
    now: i64,
) -> bool {
    if !valid_skill_name(skill) {
        return false;
    }
    let name = session_hash(agent, session_id, agent_id);
    let path = sessions_dir.join(&name);
    if !ensure_sessions_dir(sessions_dir) || is_symlink(&path) {
        return false;
    }
    let dir = open_sessions_dir(sessions_dir);
    if cfg!(target_os = "linux") && dir.is_none() {
        return false;
    }
    let line = format!("{now}\t{skill}\n");
    // `O_CREAT|O_EXCL` decides newness atomically (no metadata
    // check-then-act race); for an existing log the cap is judged
    // by fstat on the opened handle. Cap growth: refuse when the
    // current length plus this line would cross the cap (a log
    // past the cap is useless for repeat checks beyond it and must
    // not grow without bound).
    let (mut file, is_new) = match open_session_append_excl(dir.as_ref(), sessions_dir, &name) {
        Ok(file) => (file, true),
        Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
            let Ok(existing) = open_session_append(dir.as_ref(), sessions_dir, &name) else {
                return false;
            };
            let current_len = existing.metadata().map_or(u64::MAX, |m| m.len());
            if current_len + line.len() as u64 > MAX_SESSION_BYTES as u64 {
                return false;
            }
            (existing, false)
        }
        Err(_) => return false,
    };
    if file.write_all(line.as_bytes()).is_err() {
        return false;
    }
    drop(file);
    if is_new {
        cleanup_old_sessions(sessions_dir);
    }
    true
}

/// [`record_at`] at the current time.
#[must_use]
pub fn record(
    sessions_dir: &Path,
    agent: &str,
    session_id: &str,
    agent_id: &str,
    skill: &str,
) -> bool {
    record_at(sessions_dir, agent, session_id, agent_id, skill, now_secs())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    static COUNTER: AtomicU64 = AtomicU64::new(0);

    fn temp_dir(tag: &str) -> PathBuf {
        let n = COUNTER.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!(
            "sneck-pick-session-test-{}-{tag}-{n}",
            std::process::id()
        ));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("temp dir");
        dir
    }

    #[test]
    fn hash_is_stable_shaped_and_field_sensitive() {
        let h = session_hash("codex", "sess-1", "agent-9");
        assert_eq!(h.len(), 32);
        assert!(
            h.bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        );
        assert_eq!(h, session_hash("codex", "sess-1", "agent-9"));
        assert_ne!(h, session_hash("codex", "sess-1", "agent-10"));
        assert_ne!(h, session_hash("codex", "sess-2", "agent-9"));
        assert_ne!(h, session_hash("claude-code", "sess-1", "agent-9"));
        // Field boundaries matter: ("ab","c") and ("a","bc") differ.
        assert_ne!(
            session_hash("codex", "ab", "c"),
            session_hash("codex", "a", "bc")
        );
        assert!(valid_agent("codex"));
        assert!(!valid_agent("gemini"));
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn relative_path_uses_dir_fd_on_linux() {
        let base = temp_dir("relpath");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let dir = open_sessions_dir(&sessions).expect("dir handle");
        let rel = session_relative_path(Some(&dir), &sessions, "abc123");
        assert!(
            rel.to_string_lossy().contains("/proc/self/fd/"),
            "linux must resolve through the directory handle: {rel:?}"
        );
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(not(target_os = "linux"))]
    #[test]
    fn relative_path_joins_on_non_linux() {
        // Item 1: /dev/fd/<fd>/<name> is not traversable on macOS and
        // std cannot open directories on Windows, so non-Linux must
        // use the plain joined path (with the symlink guards).
        let base = temp_dir("relpath");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let rel = session_relative_path(None, &sessions, "abc123");
        assert_eq!(rel, sessions.join("abc123"));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn record_then_repeat_window() {
        let base = temp_dir("window");
        let sessions = base.join("sessions");
        let t0 = 1_700_000_000;
        assert!(record_at(&sessions, "codex", "s1", "", "pdf-tools", t0));
        assert!(already_suggested_at(
            &sessions,
            "codex",
            "s1",
            "",
            "pdf-tools",
            t0
        ));
        assert!(already_suggested_at(
            &sessions,
            "codex",
            "s1",
            "",
            "pdf-tools",
            t0 + REPEAT_WINDOW_SECS - 1
        ));
        assert!(!already_suggested_at(
            &sessions,
            "codex",
            "s1",
            "",
            "pdf-tools",
            t0 + REPEAT_WINDOW_SECS
        ));
        // A different subagent is a different log.
        assert!(!already_suggested_at(
            &sessions,
            "codex",
            "s1",
            "sub-2",
            "pdf-tools",
            t0
        ));
        assert!(!already_suggested_at(
            &sessions,
            "codex",
            "s1",
            "",
            "csv-clean",
            t0
        ));
        // File shape: <32 hex> name, epoch<TAB>skill line, no prompt text.
        let path = session_path(&sessions, "codex", "s1", "");
        assert_eq!(path.parent(), Some(sessions.as_path()));
        let raw = std::fs::read_to_string(&path).expect("log");
        assert_eq!(raw, format!("{t0}\tpdf-tools\n"));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn hostile_session_id_stays_inside() {
        let base = temp_dir("hostile");
        let sessions = base.join("sessions");
        assert!(record_at(
            &sessions,
            "codex",
            "../../evil",
            "../x",
            "pdf-tools",
            100
        ));
        // Exactly one file, inside sessions, with a hashed name.
        let entries: Vec<PathBuf> = std::fs::read_dir(&sessions)
            .expect("dir")
            .filter_map(Result::ok)
            .map(|e| e.path())
            .collect();
        assert_eq!(entries.len(), 1);
        assert!(is_session_name(
            &entries[0].file_name().expect("name").to_string_lossy()
        ));
        assert!(!base.join("evil").exists());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn malformed_and_future_lines() {
        let base = temp_dir("lines");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let path = session_path(&sessions, "codex", "s9", "");
        std::fs::write(
            &path,
            b"garbage\n\tno-epoch\n9999999999\tfuture-skill\n100\told-skill\r\n",
        )
        .expect("seed");
        let now = 1_700_000_000;
        assert!(already_suggested_at(
            &sessions,
            "codex",
            "s9",
            "",
            "future-skill",
            now
        ));
        assert!(!already_suggested_at(
            &sessions,
            "codex",
            "s9",
            "",
            "old-skill",
            now
        ));
        assert!(!already_suggested_at(
            &sessions, "codex", "s9", "", "no-epoch", now
        ));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn oversized_session_log_refuses_append() {
        let base = temp_dir("oversized");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let path = session_path(&sessions, "codex", "big", "");
        let mut content = vec![b'x'; MAX_SESSION_BYTES + 1];
        content.extend_from_slice(b"\n1\tpdf-tools\n");
        std::fs::write(&path, content).expect("seed oversized log");
        assert!(!record_at(&sessions, "codex", "big", "", "pdf-tools", 100));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn append_crossing_cap_is_refused() {
        // Item 11 repro: the cap must consider the line being
        // appended, not only the current length.
        let base = temp_dir("capcross");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let path = session_path(&sessions, "codex", "near-cap", "");
        let content = vec![b'x'; MAX_SESSION_BYTES - 2];
        std::fs::write(&path, content).expect("seed near-cap log");
        assert!(!record_at(
            &sessions,
            "codex",
            "near-cap",
            "",
            "pdf-tools",
            100
        ));
        assert_eq!(
            std::fs::metadata(&path).expect("meta").len(),
            (MAX_SESSION_BYTES - 2) as u64
        );
        let _ = std::fs::remove_dir_all(&base);
    }

    /// Calls the open helpers without the `symlink_metadata` guards, so
    /// a wrong flag number for this processor fails here.
    #[cfg(any(target_os = "linux", target_os = "macos"))]
    #[test]
    fn open_flags_refuse_links_on_this_processor() {
        let base = temp_dir("open-flags");
        let file = base.join("file.txt");
        std::fs::write(&file, b"kept").expect("file");
        let link = base.join("link.txt");
        std::os::unix::fs::symlink(&file, &link).expect("file link");
        assert!(open_read_nofollow(&file).is_ok());
        assert!(open_append(&file).is_ok());
        assert!(open_read_nofollow(&link).is_err());
        assert!(open_append(&link).is_err());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn open_flags_accept_only_a_real_sessions_folder() {
        let base = temp_dir("open-dir");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let link = base.join("link");
        std::os::unix::fs::symlink(&sessions, &link).expect("folder link");
        assert!(open_sessions_dir(&sessions).is_some());
        assert!(open_sessions_dir(&link).is_none());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn symlinked_session_file_is_not_followed() {
        let base = temp_dir("symlink");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let target = base.join("target.txt");
        std::fs::write(&target, b"123\tpdf-tools\n").expect("target");
        std::os::unix::fs::symlink(&target, session_path(&sessions, "codex", "s1", ""))
            .expect("link");
        assert!(!already_suggested_at(
            &sessions,
            "codex",
            "s1",
            "",
            "pdf-tools",
            200
        ));
        assert!(!record_at(&sessions, "codex", "s1", "", "pdf-tools", 200));
        assert_eq!(std::fs::read(&target).expect("read"), b"123\tpdf-tools\n");
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn modes_are_private_on_unix() {
        use std::os::unix::fs::PermissionsExt;
        let base = temp_dir("modes");
        let sessions = base.join("picker").join("sessions");
        assert!(record_at(&sessions, "codex", "s1", "", "pdf-tools", 100));
        let dir_mode = std::fs::metadata(&sessions)
            .expect("dir")
            .permissions()
            .mode();
        assert_eq!(dir_mode & 0o777, 0o700);
        let file_mode = std::fs::metadata(session_path(&sessions, "codex", "s1", ""))
            .expect("file")
            .permissions()
            .mode();
        assert_eq!(file_mode & 0o777, 0o600);
        let _ = std::fs::remove_dir_all(&base);
    }

    // Duration::from_days is not stable in this toolchain, so the test
    // spells the seconds out.
    #[allow(clippy::duration_suboptimal_units)]
    #[cfg(unix)]
    #[test]
    fn new_session_file_cleans_old_files() {
        let base = temp_dir("cleanup");
        let sessions = base.join("sessions");
        std::fs::create_dir_all(&sessions).expect("dir");
        let old = sessions.join("a".repeat(32));
        let fresh = sessions.join("b".repeat(32));
        let foreign = sessions.join("notes.txt");
        for path in [&old, &fresh, &foreign] {
            std::fs::write(path, b"1\tskill\n").expect("seed");
        }
        let long_ago = SystemTime::now() - std::time::Duration::from_secs(31 * 86_400);
        std::fs::File::options()
            .write(true)
            .open(&old)
            .expect("open old")
            .set_times(std::fs::FileTimes::new().set_modified(long_ago))
            .expect("set times");
        // Creating a new session file triggers the bounded cleanup.
        assert!(record_at(
            &sessions,
            "codex",
            "brand-new",
            "",
            "pdf-tools",
            100
        ));
        assert!(!old.exists());
        assert!(fresh.exists());
        assert!(foreign.exists());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn concurrent_appends_keep_lines_intact() {
        let base = temp_dir("concurrent");
        let sessions = base.join("sessions");
        let mut handles = Vec::new();
        for i in 0..8 {
            let sessions = sessions.clone();
            handles.push(std::thread::spawn(move || {
                for j in 0..25 {
                    assert!(record_at(
                        &sessions,
                        "codex",
                        "shared",
                        "",
                        &format!("skill-{i}-{j}"),
                        100 + i
                    ));
                }
            }));
        }
        for handle in handles {
            handle.join().expect("writer thread");
        }
        let raw =
            std::fs::read_to_string(session_path(&sessions, "codex", "shared", "")).expect("log");
        let lines: Vec<&str> = raw.lines().collect();
        assert_eq!(lines.len(), 200);
        for line in lines {
            let mut parts = line.split('\t');
            let epoch = parts.next().expect("epoch");
            assert!(!epoch.is_empty() && epoch.bytes().all(|b| b.is_ascii_digit()));
            let skill = parts.next().expect("skill");
            assert!(valid_skill_name(skill), "line: {line}");
            assert_eq!(parts.next(), None, "line: {line}");
        }
        let _ = std::fs::remove_dir_all(&base);
    }
}
