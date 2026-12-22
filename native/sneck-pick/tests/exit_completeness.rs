//! A hook's durable side effects (session line and index) must be complete
//! when the process exits without running destructors.

use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const BIN: &str = env!("CARGO_BIN_EXE_sneck-pick");

fn temp_base(tag: &str) -> PathBuf {
    let dir =
        std::env::temp_dir().join(format!("sneck-pick-exit-test-{}-{tag}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).expect("temp base");
    dir
}

fn command(base: &Path, action: &str) -> Command {
    let home = base.join("home");
    let claude = base.join("claude");
    let codex = base.join("codex");
    let tmp = base.join("tmp");
    for dir in [&home, &claude, &codex, &tmp] {
        std::fs::create_dir_all(dir).expect("env dir");
    }
    let mut cmd = Command::new(BIN);
    cmd.arg(action)
        .arg("--agent")
        .arg("claude-code")
        .arg("--data")
        .arg(base.join("data").join("sneck"))
        .env_remove("SNECK_PICK_OFF")
        .env_remove("SNECK_PICK_DEBUG")
        .env("LANG", "C.UTF-8")
        .env("HOME", &home)
        .env("USERPROFILE", &home)
        .env("CLAUDE_CONFIG_DIR", &claude)
        .env("CODEX_HOME", &codex)
        .env("TMPDIR", &tmp);
    cmd
}

#[test]
fn hook_exit_leaves_complete_session_and_index() {
    let base = temp_base("hook");
    let skill = base
        .join("claude")
        .join("skills")
        .join("pdf-tools")
        .join("SKILL.md");
    std::fs::create_dir_all(skill.parent().expect("skill parent")).expect("skill dir");
    std::fs::write(
        &skill,
        "---\nname: pdf-tools\ndescription: Make PDF files from documents\n---\npdf pages rendering\n",
    )
    .expect("skill doc");

    let build = command(&base, "build")
        .output()
        .expect("run build subcommand");
    assert!(build.status.success(), "build failed");
    assert!(
        String::from_utf8_lossy(&build.stdout).contains("\"complete\":true"),
        "build output: {}",
        String::from_utf8_lossy(&build.stdout)
    );

    let mut hook = command(&base, "hook")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("spawn hook");
    hook.stdin
        .take()
        .expect("hook stdin")
        .write_all(
            br#"{"prompt":"Please make a PDF from this document.","session_id":"exit-test-1"}"#,
        )
        .expect("write hook stdin");
    let out = hook.wait_with_output().expect("wait hook");
    assert!(out.status.success(), "hook failed: {out:?}");
    assert!(out.stderr.is_empty(), "hook stderr: {:?}", out.stderr);
    assert!(
        out.stdout.ends_with(b"\n") && !out.stdout.is_empty(),
        "hook output: {:?}",
        out.stdout
    );
    assert!(
        String::from_utf8_lossy(&out.stdout).contains("pdf-tools"),
        "hook output: {}",
        String::from_utf8_lossy(&out.stdout)
    );

    // The session file must hold a complete, newline-terminated line after
    // the process exited without running destructors.
    let sessions = base
        .join("data")
        .join("sneck")
        .join("picker")
        .join("sessions");
    let entries: Vec<PathBuf> = std::fs::read_dir(&sessions)
        .expect("sessions dir")
        .filter_map(Result::ok)
        .map(|entry| entry.path())
        .collect();
    assert_eq!(entries.len(), 1, "session entries: {entries:?}");
    let name = entries[0]
        .file_name()
        .and_then(|n| n.to_str())
        .expect("session file name");
    assert_eq!(name.len(), 32);
    assert!(
        name.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    );
    let session = std::fs::read_to_string(&entries[0]).expect("read session");
    assert!(
        session.ends_with('\n'),
        "session not newline terminated: {session:?}"
    );
    let lines: Vec<&str> = session.lines().collect();
    assert_eq!(lines.len(), 1, "session lines: {lines:?}");
    let (epoch, skill_name) = lines[0].split_once('\t').expect("session tab");
    assert!(!epoch.is_empty() && epoch.bytes().all(|b| b.is_ascii_digit()));
    assert_eq!(skill_name, "pdf-tools");

    // The saved index must load completely and verify fresh.
    let check = command(&base, "--self-check")
        .output()
        .expect("run self-check");
    assert!(
        check.status.success(),
        "self-check failed: {}",
        String::from_utf8_lossy(&check.stdout)
    );
    let check_out = String::from_utf8_lossy(&check.stdout);
    assert!(check_out.contains("\"ok\":true"), "self-check: {check_out}");
    assert!(
        check_out.contains("\"exists\":true"),
        "self-check: {check_out}"
    );
    let info = command(&base, "index-info")
        .output()
        .expect("run index-info");
    assert!(info.status.success());
    let info_out = String::from_utf8_lossy(&info.stdout);
    assert!(
        info_out.contains("\"fresh\":true"),
        "index-info: {info_out}"
    );
    assert!(
        info_out.contains("\"problem\":null"),
        "index-info: {info_out}"
    );

    let _ = std::fs::remove_dir_all(&base);
}
