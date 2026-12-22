#![forbid(unsafe_code)]
//! sneck-pick binary: `hook`, `explain`, `--version`.
//!
//! The hook path follows the design contract: read at most 4 MiB of stdin,
//! print nothing or exactly one JSON object and a newline, always exit 0
//! with nothing on stderr (except when `SNECK_PICK_DEBUG=1`), and give up
//! silently after one second. Panics are caught around dispatch. All
//! output goes through fallible writers whose errors are ignored: a
//! closed stdout (or stderr) must never panic the hook.

use sneck_pick::build::{self, VerifiedSkill};
use sneck_pick::index::IndexFile;
use sneck_pick::json::{
    BraceScanner, BraceStatus, MAX_INPUT_BYTES, parse_hook_fields, write_json_string,
};
use sneck_pick::rank::rank_entries;
use sneck_pick::roots;
use sneck_pick::session;
use sneck_pick::settings;
use sneck_pick::{Deadline, debug_enabled, debug_log};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::Duration;

const VERSION: &str = env!("CARGO_PKG_VERSION");
const USAGE: &str = "usage: sneck-pick hook --agent AGENT --data DIR\n       sneck-pick explain --data DIR [--agent AGENT]\n       sneck-pick index-info --data DIR [--agent AGENT]\n       sneck-pick build --data DIR [--agent AGENT]\n       sneck-pick --self-check --data DIR [--agent AGENT]\n       sneck-pick --notices\n       sneck-pick --version [--verbose]";
/// The hook's one-second budget (design point 7). The installed hook
/// timeout of 5 seconds is the second line of defence.
const HOOK_BUDGET: Duration = Duration::from_secs(1);

fn main() {
    install_panic_hook();
    std::process::exit(real_main());
}

/// In hook mode Rust's default panic output would write to stderr,
/// breaking the silent contract. Install a hook that only speaks in
/// debug mode (through a fallible write); the `catch_unwind` wrapper in
/// `real_main` maps the panic to an exit code.
fn install_panic_hook() {
    std::panic::set_hook(Box::new(|info| {
        if debug_enabled() {
            use std::io::Write;
            let mut stderr = std::io::stderr().lock();
            let _ = writeln!(stderr, "sneck-pick: panic: {info}");
            let _ = stderr.flush();
        }
    }));
}

fn write_stdout(bytes: &[u8]) {
    let stdout = std::io::stdout();
    let mut handle = stdout.lock();
    let _ = handle.write_all(bytes);
    let _ = handle.flush();
}

fn write_stderr_line(message: &str) {
    let stderr = std::io::stderr();
    let mut handle = stderr.lock();
    let _ = writeln!(handle, "{message}");
    let _ = handle.flush();
}

/// Ends the process without running destructors of data still owned by
/// the subcommand frames. Every output and durable write has already
/// been flushed, synced and closed, and the hook only has pure-memory
/// structures left (`IndexFile`, path strings, vectors); skipping their
/// deallocation saves the exit teardown on large catalogues. Nothing in
/// this crate has a `Drop` with side effects outside tests.
fn exit_now(code: i32) -> ! {
    std::process::exit(code)
}

fn real_main() -> i32 {
    let args: Vec<std::ffi::OsString> = std::env::args_os().collect();
    let mode_is_hook = args.get(1).is_some_and(|a| a == "hook");
    if mode_is_hook {
        start_watchdog(HOOK_BUDGET);
    }
    let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| dispatch(&args)));
    let Ok(code) = outcome else {
        debug_log("panic caught; staying silent");
        return exit_code_for_panic(mode_is_hook);
    };
    code
}

/// A caught panic is exit 0 in hook mode (the design's always-exit-0
/// rule) and exit 1 elsewhere.
fn exit_code_for_panic(is_hook: bool) -> i32 {
    i32::from(!is_hook)
}

/// The watchdog: when the budget expires, exit 0 silently, whatever the
/// main thread is blocked in (a read on a dead network folder cannot be
/// interrupted by the deadline checks in the loops). Nothing is
/// half-written in the normal paths: the index save writes its temp
/// file in chunks, checks the deadline between chunks, and deletes
/// its own temp file on expiry (the builder also reserves estimated
/// save time so a save normally finishes well inside the budget),
/// the session line is a single append write, and stdout is written
/// once at the very end. A hard watchdog kill can still orphan one
/// temp file, which the next save removes (`cleanup_stale_temps`).
fn start_watchdog(budget: Duration) {
    // A failed spawn (process/thread limits) must never panic outside
    // the caught dispatch: the in-loop deadline checks remain as the
    // guard, the watchdog is only the backstop for blocked reads.
    let _ = std::thread::Builder::new()
        .name("sneck-pick-watchdog".to_owned())
        .spawn(move || {
            std::thread::sleep(budget);
            debug_log("deadline exceeded; exiting silently");
            std::process::exit(0);
        });
}

fn dispatch(args: &[std::ffi::OsString]) -> i32 {
    let Some(first) = args.get(1).map(|a| a.to_string_lossy().into_owned()) else {
        write_stderr_line(USAGE);
        return 2;
    };
    match first.as_str() {
        "--version" | "-V" | "version" => {
            if args.get(2).is_some_and(|a| a == "--verbose") {
                write_stdout(
                    format!(
                        "sneck-pick {VERSION}\nrankB embedded data licences (MIT / ODC-BY / PSF): run `sneck-pick --notices` (see data/NOTICE.md)\n"
                    )
                    .as_bytes(),
                );
            } else {
                write_stdout(format!("sneck-pick {VERSION}\n").as_bytes());
            }
            0
        }
        "-h" | "--help" | "help" => {
            write_stdout(format!("{USAGE}\n").as_bytes());
            0
        }
        "hook" => hook(args),
        "explain" => explain(args),
        "index-info" => index_info(args),
        "build" => build_cmd(args),
        "--self-check" => self_check(args),
        "--notices" | "notices" => {
            write_stdout(include_str!("../data/NOTICE.md").as_bytes());
            0
        }
        _ => {
            write_stderr_line(USAGE);
            2
        }
    }
}

/// Parsed `--data` / `--agent` / `--k` flags, in any order, `--flag value`
/// or `--flag=value` forms. Unknown flags are ignored.
struct Flags {
    data: Option<PathBuf>,
    agent: Option<String>,
    k: Option<usize>,
}

fn parse_flags(args: &[std::ffi::OsString]) -> Flags {
    let mut flags = Flags {
        data: None,
        agent: None,
        k: None,
    };
    let mut i = 2usize;
    while i < args.len() {
        let arg = args[i].to_string_lossy().into_owned();
        let (name, inline_value) = match arg.split_once('=') {
            Some((n, v)) if n.starts_with("--") => (n.to_owned(), Some(v.to_owned())),
            _ => (arg.clone(), None),
        };
        let take_value = |i: &mut usize, inline: Option<String>| -> Option<String> {
            if let Some(v) = inline {
                return Some(v);
            }
            let next = args.get(*i + 1)?;
            let next_text = next.to_string_lossy().into_owned();
            if next_text.starts_with("--") {
                return None;
            }
            *i += 1;
            Some(next_text)
        };
        match name.as_str() {
            "--data" => {
                if let Some(v) = take_value(&mut i, inline_value) {
                    flags.data = Some(PathBuf::from(v));
                }
            }
            "--agent" => {
                if let Some(v) = take_value(&mut i, inline_value) {
                    flags.agent = Some(v);
                }
            }
            "--k" => {
                if let Some(v) = take_value(&mut i, inline_value) {
                    flags.k = v.parse::<usize>().ok();
                }
            }
            _ => {}
        }
        i += 1;
    }
    flags
}

fn is_symlink_path(path: &Path) -> bool {
    std::fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink())
}

/// Reads hook stdin up to `limit` bytes, stopping as soon as the closing
/// brace of the top-level JSON object arrives instead of waiting for end
/// of file: some hosts leave stdin open after writing the object. Bytes
/// past the closing brace in the same chunk are dropped. On EOF before
/// the object closes, everything read is returned for the parser to
/// judge. `None` on read error or when the object exceeds the limit.
fn read_hook_stdin(limit: usize) -> Option<Vec<u8>> {
    let stdin = std::io::stdin();
    let mut handle = stdin.lock();
    let mut buf: Vec<u8> = Vec::new();
    let mut scanner = BraceScanner::new();
    let mut chunk = [0u8; 8192];
    loop {
        let read = handle.read(&mut chunk).ok()?;
        if read == 0 {
            break;
        }
        let status = scanner.feed(&chunk[..read], buf.len());
        buf.extend_from_slice(&chunk[..read]);
        match status {
            BraceStatus::Complete(end) => {
                if end > limit {
                    return None;
                }
                buf.truncate(end);
                return Some(buf);
            }
            BraceStatus::NotObject => return Some(buf),
            BraceStatus::Incomplete => {
                if buf.len() > limit {
                    return None;
                }
            }
        }
    }
    if buf.len() > limit {
        return None;
    }
    Some(buf)
}

/// Reads stdin up to `limit` bytes (limit + 1 read to detect overflow).
/// Returns None on read error or if the input exceeds the limit.
fn read_stdin_limited(limit: usize) -> Option<Vec<u8>> {
    let mut buf = Vec::new();
    let stdin = std::io::stdin();
    let mut handle = stdin.lock();
    handle
        .by_ref()
        .take((limit as u64).saturating_add(1))
        .read_to_end(&mut buf)
        .ok()?;
    if buf.len() > limit {
        return None;
    }
    Some(buf)
}

/// Loads the saved index when it is still fresh (every candidate
/// document, settings file and folder checked by stat), otherwise
/// rebuilds it from the folders and tries to save it. A rebuild that
/// cannot be saved still answers from memory. `None` only when the
/// deadline passes during a rebuild or building fails outright.
/// How long one hook prompt may spend building missing per-skill
/// entries before saving what it has and staying silent until the
/// index is complete (the next prompt resumes).
const ENTRY_BUILD_BUDGET: Duration = Duration::from_millis(600);

/// Outcome of loading/building for one prompt. `index` is the
/// previous saved index when the catalogue is over the 5,000-skill
/// limit (`over_limit`): callers must stay silent and never build,
/// publish or rank a truncated catalogue. `None` from
/// `load_or_build` means unavailable (deadline/failure) as before.
struct Loaded {
    index: Option<IndexFile>,
    verified: Vec<VerifiedSkill>,
    /// State bits: `LOAD_RANKABLE` (fully covered, may rank) |
    /// `LOAD_OVER_LIMIT` (catalogue over cap) | `LOAD_DURABLE` (this
    /// exact index is saved on disk) | `LOAD_TOO_LARGE` (assembled
    /// index would exceed the byte cap).
    state: u8,
    /// Stored mirror groups (identity + every copy's paths) for
    /// per-path policy checks before suggesting a mirrored name.
    mirror_groups: Vec<build::MirrorGroup>,
}

/// `Loaded.state` bits.
const LOAD_RANKABLE: u8 = 1;
const LOAD_OVER_LIMIT: u8 = 2;
const LOAD_DURABLE: u8 = 4;
const LOAD_TOO_LARGE: u8 = 8;

/// Excludes mirrored identities whose per-copy policy decisions
/// differ: path-specific policy (Codex path selectors, per-folder
/// openai.yaml) can allow the kept copy while blocking another
/// equivalent copy, and the first root's choice must not silently
/// ignore the other copy's off-switch (item 4). Copies sharing one
/// physical directory resolve to the same real paths inside
/// `allows_skill`, so they naturally agree.
fn exclude_differing_mirror_policies(
    allowed: &mut Vec<usize>,
    verified: &[VerifiedSkill],
    groups: &[build::MirrorGroup],
    agent: &str,
    effective: &settings::Effective,
    deadline: Option<Deadline>,
) {
    for group in groups {
        let Some(kept) = verified.iter().find(|v| v.entry_index == group.entry_index) else {
            continue;
        };
        let kept_decision =
            effective.allows_skill(agent, &kept.name, &kept.doc_path, &kept.dir_path, deadline);
        let differ = group.members.iter().any(|(doc, dir)| {
            effective.allows_skill(agent, &group.identity, doc, dir, deadline) != kept_decision
        });
        if differ {
            allowed.retain(|&i| i != group.entry_index);
        }
    }
}

/// Loads the saved index when every current skill verifies against
/// it, otherwise builds (or continues building) it. With
/// `complete_build` there are no deadlines (`explain` and the `build`
/// subcommand); otherwise entry building gets at most
/// [`ENTRY_BUILD_BUDGET`] inside the hook's overall deadline and the
/// scan the hook deadline itself. Returns the index, the skills
/// verified against the live filesystem this prompt, and whether the
/// catalog is fully covered (rankable).
#[allow(clippy::too_many_lines)]
fn load_or_build(
    picker_dir: &Path,
    agent: &str,
    deadline: Option<Deadline>,
    complete_build: bool,
) -> Option<Loaded> {
    let folders = roots::skill_folders(agent);
    let previous = build::load_saved(picker_dir, agent);
    let (enumerated, scan_complete, over_limit) = build::enumerate(
        &folders,
        agent,
        if complete_build { None } else { deadline },
    )?;
    if over_limit {
        // Over the catalogue cap: never build, publish or rank a
        // truncated catalogue, and leave any saved index intact.
        return Some(Loaded {
            index: previous,
            verified: Vec::new(),
            state: LOAD_OVER_LIMIT,
            mirror_groups: Vec::new(),
        });
    }
    if let Some(prev) = &previous
        && let Some(verified) = build::verify_current_within(
            prev,
            &enumerated,
            if complete_build { None } else { deadline },
        )
    {
        if prev.complete() {
            let index = previous.unwrap();
            let mirror_groups = build::mirror_groups(&index, &enumerated);
            return Some(Loaded {
                index: Some(index),
                verified,
                state: LOAD_RANKABLE | LOAD_DURABLE,
                mirror_groups,
            });
        }
        if !scan_complete {
            // Partial scan: do not trust coverage, do not repair.
            let index = previous.unwrap();
            let mirror_groups = build::mirror_groups(&index, &enumerated);
            return Some(Loaded {
                index: Some(index),
                verified,
                state: 0,
                mirror_groups,
            });
        }
        // Incomplete file, but every current skill verifies against
        // it after a complete scan: rank from it this prompt and
        // rewrite it COMPLETE (one write), so it repairs itself
        // instead of silencing every prompt forever.
        if let Some(bytes) = build::complete_bytes(prev) {
            let saved = build::save_index(picker_dir, agent, &bytes, deadline);
            if let Some(repaired) = sneck_pick::index::IndexFile::load_from_bytes(bytes) {
                let mirror_groups = build::mirror_groups(&repaired, &enumerated);
                return Some(Loaded {
                    index: Some(repaired),
                    verified,
                    state: LOAD_RANKABLE | (u8::from(saved) * LOAD_DURABLE),
                    mirror_groups,
                });
            }
        }
        let index = previous.unwrap();
        let mirror_groups = build::mirror_groups(&index, &enumerated);
        return Some(Loaded {
            index: Some(index),
            verified,
            state: 0,
            mirror_groups,
        });
    }
    if deadline.is_some_and(|d| d.expired()) {
        return None;
    }
    let entry_deadline = if complete_build {
        None
    } else {
        deadline.map(|d| d.earliest(Deadline::after(ENTRY_BUILD_BUDGET)))
    };
    let outcome = match build::build_partial_enumerated(
        &enumerated,
        agent,
        scan_complete,
        entry_deadline,
        deadline,
        previous.as_ref(),
    ) {
        Ok(outcome) => outcome,
        Err(build::BuildFail::TooLarge) => {
            return Some(Loaded {
                index: previous,
                verified: Vec::new(),
                state: LOAD_TOO_LARGE,
                mirror_groups: Vec::new(),
            });
        }
        Err(build::BuildFail::Failed) => return None,
    };
    let saved = build::save_index(picker_dir, agent, &outcome.bytes, deadline);
    let mirror_groups = build::mirror_groups(&outcome.index, &enumerated);
    Some(Loaded {
        index: Some(outcome.index),
        verified: outcome.verified,
        state: (u8::from(outcome.complete) * LOAD_RANKABLE) | (u8::from(saved) * LOAD_DURABLE),
        mirror_groups,
    })
}

/// The picker is off when `SNECK_PICK_OFF=1` is set or when the file
/// `DIR/picker/off` exists. Checked before stdin is read: off means the
/// hook does nothing at all, not even index maintenance.
fn picker_is_off(data: &Path) -> bool {
    if std::env::var_os("SNECK_PICK_OFF").is_some_and(|v| v == "1") {
        return true;
    }
    std::fs::symlink_metadata(data.join("picker").join("off")).is_ok()
}

#[allow(clippy::too_many_lines)] // one linear prompt pipeline
fn hook(args: &[std::ffi::OsString]) -> i32 {
    // Every path out of the hook exits 0. `real_main` also catches panics
    // and the watchdog enforces the one-second budget.
    if std::env::var_os("SNECK_PICK_OFF").is_some_and(|v| v == "1") {
        exit_now(0);
    }
    let deadline = Deadline::after(HOOK_BUDGET);
    let flags = parse_flags(args);
    let Some(data) = flags.data else {
        debug_log("hook: missing --data");
        exit_now(0);
    };
    if picker_is_off(&data) {
        exit_now(0);
    }
    let agent = flags.agent.unwrap_or_else(|| "claude-code".to_owned());
    if !session::valid_agent(&agent) {
        debug_log("hook: unknown agent");
        exit_now(0);
    }
    let Some(input) = read_hook_stdin(MAX_INPUT_BYTES) else {
        debug_log("hook: stdin unreadable or over the 4 MiB limit");
        exit_now(0);
    };
    let Some(fields) = parse_hook_fields(&input) else {
        debug_log("hook: invalid hook JSON");
        exit_now(0);
    };
    let Some(prompt) = fields.prompt else {
        debug_log("hook: no prompt field");
        exit_now(0);
    };
    if prompt_silence_reason(&prompt).is_some() {
        debug_log("hook: silent prompt kind");
        exit_now(0);
    }
    let picker_dir = data.join("picker");
    if is_symlink_path(&picker_dir) {
        debug_log("hook: picker directory is a symlink");
        exit_now(0);
    }
    let Some(loaded) = load_or_build(&picker_dir, &agent, Some(deadline), false) else {
        debug_log("hook: index unavailable");
        exit_now(0);
    };
    if loaded.state & LOAD_OVER_LIMIT != 0 {
        debug_log("hook: catalogue over the 5000-skill limit");
        exit_now(0);
    }
    if loaded.state & LOAD_TOO_LARGE != 0 {
        debug_log("hook: index would exceed the byte cap");
        exit_now(0);
    }
    let mirror_groups = loaded.mirror_groups;
    let rankable = loaded.state & LOAD_RANKABLE != 0;
    let (Some(index), verified) = (loaded.index, loaded.verified) else {
        debug_log("hook: index unavailable");
        exit_now(0);
    };
    // Agent policy is read fresh on every prompt and never cached in
    // the index; blocked reasons go to debug output only.
    let effective = settings::load_effective(&agent, Some(deadline));
    for reason in &effective.blocked_reasons {
        debug_log(reason);
    }
    if prompt_names_installed_skill(&prompt, &index) {
        debug_log("hook: prompt already names an installed skill");
        exit_now(0);
    }
    let sessions_dir = picker_dir.join("sessions");
    let session_id = fields.session_id.as_deref().unwrap_or("");
    let agent_id = fields.agent_id.as_deref().unwrap_or("");
    // Reference-exact firing over policy-allowed verified skills:
    // only the top-ranked allowed skill may be named, and only when
    // its fire score passes the strict threshold. If it was already
    // suggested within the repeat window, stay silent; never fall
    // through to the second.
    if !rankable {
        debug_log("hook: index incomplete (building)");
        exit_now(0);
    }
    let mut allowed: Vec<usize> = verified
        .iter()
        .filter(|v| {
            effective.allows_skill(&agent, &v.name, &v.doc_path, &v.dir_path, Some(deadline))
        })
        .map(|v| v.entry_index)
        .collect();
    exclude_differing_mirror_policies(
        &mut allowed,
        &verified,
        &mirror_groups,
        &agent,
        &effective,
        Some(deadline),
    );
    let ranked = rank_entries(&index, &allowed, &prompt, 1, Some(deadline));
    let Some(top) = ranked.first() else {
        debug_log("hook: no usable candidate");
        exit_now(0);
    };
    if !sneck_pick::rank::fires(top.fire) {
        debug_log("hook: top skill below fire threshold");
        exit_now(0);
    }
    // Last line of defence: nothing but a rule-valid skill name may
    // ever reach the output (load/verify already reject these).
    if !sneck_pick::index::valid_skill_name(&top.entry.name) {
        debug_log("hook: top skill name is not rule-valid");
        exit_now(0);
    }
    if session::already_suggested(&sessions_dir, &agent, session_id, agent_id, &top.entry.name) {
        debug_log("hook: top skill already suggested recently");
        exit_now(0);
    }
    // Recording is best effort: a full or read-only disk must not stop
    // the suggestion (and must not print anything).
    let _ = session::record(&sessions_dir, &agent, session_id, agent_id, &top.entry.name);
    let sentence = format!(
        "The installed skill `{}` may help with this task. If it fits, load it before starting; otherwise ignore this note.",
        top.entry.name
    );
    write_hook_output(&sentence);
    exit_now(0)
}

/// The shared hook and explain guard, in precedence order. Normalize only
/// once for the no-skills and whole-prompt approval checks.
fn prompt_silence_reason(prompt: &str) -> Option<&'static str> {
    match prompt.trim_start().chars().next() {
        None => return Some("empty"),
        Some('/' | '$' | '!') => return Some("slash"),
        _ => {}
    }
    let normalized = normalize_for_phrases(prompt);
    if asks_for_no_skills(&normalized) {
        return Some("no_skills_request");
    }
    if prompt_is_approval(&normalized) {
        return Some("approval");
    }
    prompt_is_host_message(prompt).then_some("host_message")
}

/// True when the prompt mentions an installed skill as `/name` or
/// `$name` anywhere (the user, or another hook, already chose it).
fn prompt_names_installed_skill(prompt: &str, index: &IndexFile) -> bool {
    prompt.match_indices(['/', '$']).any(|(offset, _)| {
        let tail = &prompt[offset + 1..];
        // The accepted token bytes are ASCII, so this slice ends on a
        // character boundary even when the surrounding prompt is Unicode.
        let len = tail
            .bytes()
            .take_while(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
            .count();
        len != 0
            && index
                .entry_by_name(&tail[..len])
                .is_some_and(|entry| entry.kind == sneck_pick::index::KIND_ENABLED)
    })
}

/// Phrases that ask for no skills at all. Small and literal by design,
/// and deliberately imperative only: each phrase is an instruction to
/// the agent ("don't use any skills", "without using skills"), matched
/// on word boundaries in the normalized prompt. Bare fragments like
/// "no skills" or "no skill issues" are not instructions and do not
/// match, so "no skill issues here" and "don't skip the skills section"
/// still get a suggestion.
const NO_SKILL_PHRASES: [&str; 16] = [
    "do not use any skills",
    "do not use skills",
    "do not use any skill",
    "do not use a skill",
    "do not use skill",
    "don't use any skills",
    "don't use skills",
    "don't use any skill",
    "don't use a skill",
    "without using skills",
    "without using any skills",
    "without using a skill",
    "without using any skill",
    "never use any skills",
    "never use skills",
    "never use a skill",
];

fn normalize_for_phrases(prompt: &str) -> String {
    let mut out = String::with_capacity(prompt.len());
    let mut last_was_space = true; // also trims the front
    for ch in prompt.chars() {
        let ch = if ch == '\u{2019}' { '\'' } else { ch };
        for lowered in ch.to_lowercase() {
            if lowered.is_whitespace() {
                if !last_was_space {
                    out.push(' ');
                    last_was_space = true;
                }
            } else {
                out.push(lowered);
                last_was_space = false;
            }
        }
    }
    while out.ends_with(' ') {
        out.pop();
    }
    out
}

fn contains_phrase(haystack: &str, phrase: &str) -> bool {
    let mut from = 0usize;
    while let Some(found) = haystack[from..].find(phrase) {
        let start = from + found;
        let end = start + phrase.len();
        let before_ok = haystack[..start]
            .chars()
            .next_back()
            .is_none_or(|c| !c.is_alphanumeric());
        let after_ok = haystack[end..]
            .chars()
            .next()
            .is_none_or(|c| !c.is_alphanumeric());
        if before_ok && after_ok {
            return true;
        }
        from = start + 1;
    }
    false
}

/// True when the normalized prompt asks for no skills.
fn asks_for_no_skills(normalized: &str) -> bool {
    NO_SKILL_PHRASES
        .iter()
        .any(|phrase| contains_phrase(normalized, phrase))
}

/// Whole-prompt approvals and acknowledgements, matched on the whole
/// normalized prompt (lowercase, punctuation treated as word breaks,
/// whitespace collapsed) against this short list. A prefix or substring
/// match would silence real requests that merely start with "yes" or
/// contain "thanks", and would say nothing about other languages; the
/// whole-prompt rule leaves "do all of them now" and non-Latin requests
/// to the ranking.
const APPROVAL_PHRASES: [&str; 26] = [
    "yes",
    "yeah",
    "yep",
    "ok",
    "okay",
    "ok go ahead",
    "okay go ahead",
    "go ahead",
    "continue",
    "please continue",
    "thanks",
    "thank you",
    "thanks a lot",
    "sure",
    "sure thing",
    "approved",
    "approve",
    "lgtm",
    "looks good",
    "sounds good",
    "do it",
    "all good",
    "got it",
    "perfect",
    "great",
    "fine",
];

fn prompt_is_approval(normalized: &str) -> bool {
    // The longest approval has three words. A fourth rules it out
    // without collecting or joining the rest of the prompt.
    let mut words = normalized
        .split_whitespace()
        .map(|w| w.trim_matches(|c: char| !c.is_alphanumeric()))
        .filter(|w| !w.is_empty());
    let first_words = [words.next(), words.next(), words.next()];
    if words.next().is_some() {
        return false;
    }
    APPROVAL_PHRASES
        .iter()
        .any(|phrase| phrase.split(' ').eq(first_words.into_iter().flatten()))
}

/// Host messages that arrive dressed as prompts. Sources: the installed
/// Claude Code 2.1.346 and Codex 0.177.4 on the reference machine store
/// user turns beginning with these tags in their session transcripts
/// (counted in the message envelopes on 2026-12-18: `<task-notification>`
/// for background-agent completions, `<command-name>` and friends for
/// slash-command expansions, `<local-command-*>` for local command
/// output, `<system-reminder>` for injected reminders; Codex uses
/// `<turn_aborted>` and `<environment_context>`), and the design's
/// review record cites meta-router #71 for host notifications arriving
/// as prompts. A prompt that merely mentions one of these tags later
/// does not match: only a leading tag marks a host message.
const HOST_TAGS: [&str; 9] = [
    "<task-notification>",
    "<system-reminder>",
    "<command-name>",
    "<command-message>",
    "<command-args>",
    "<local-command-stdout>",
    "<local-command-caveat>",
    "<turn_aborted>",
    "<environment_context>",
];

fn prompt_is_host_message(prompt: &str) -> bool {
    let trimmed = prompt.trim_start();
    HOST_TAGS.iter().any(|tag| trimmed.starts_with(tag))
}

fn write_hook_output(sentence: &str) {
    let mut out: Vec<u8> = Vec::new();
    out.extend_from_slice(
        b"{\"hookSpecificOutput\":{\"hookEventName\":\"UserPromptSubmit\",\"additionalContext\":",
    );
    write_json_string(&mut out, sentence);
    out.extend_from_slice(b"}}\n");
    // A closed pipe is a normal event (the agent hung up): ignore errors.
    write_stdout(&out);
}

/// The outcome of an `explain` call: what `hook` would name for this
/// prompt (`pick`), why it would stay silent (`silent_reason`), the raw
/// top-5 ranking (`results`, empty when no index was consulted), and how
/// many skills the consulted index holds after exclusions (`skills`).
struct ExplainOutcome {
    pick: Option<String>,
    silent_reason: Option<&'static str>,
    results: Vec<(String, f64)>,
    skills: usize,
}

/// Applies every hook rule except the per-session repeat window to one
/// prompt against one index (`None` when off or no index is available).
/// Pure: writes nothing, records no session.
#[allow(clippy::too_many_arguments)] // one call site per mode, see callers
fn explain_outcome(
    prompt: &str,
    off: bool,
    index: Option<&IndexFile>,
    verified: &[VerifiedSkill],
    state: u8,
    mirror_groups: &[build::MirrorGroup],
    effective: &settings::Effective,
    agent: &str,
    k: usize,
) -> ExplainOutcome {
    let mut outcome = ExplainOutcome {
        pick: None,
        silent_reason: None,
        results: Vec::new(),
        skills: 0,
    };
    if off {
        outcome.silent_reason = Some("off");
        return outcome;
    }
    if state & LOAD_OVER_LIMIT != 0 {
        outcome.skills = index.map_or(0, |i| i.enabled_entries().len());
        outcome.silent_reason = Some("too_many_skills");
        return outcome;
    }
    if state & LOAD_TOO_LARGE != 0 {
        outcome.skills = index.map_or(0, |i| i.enabled_entries().len());
        outcome.silent_reason = Some("index_too_large");
        return outcome;
    }
    let Some(index) = index else {
        outcome.silent_reason = Some("no_skills");
        return outcome;
    };
    outcome.skills = index.enabled_entries().len();
    // Policy is applied fresh here, exactly as in the hook: only
    // verified, policy-allowed skills are ranked.
    let mut allowed: Vec<usize> = verified
        .iter()
        .filter(|v| effective.allows_skill(agent, &v.name, &v.doc_path, &v.dir_path, None))
        .map(|v| v.entry_index)
        .collect();
    exclude_differing_mirror_policies(
        &mut allowed,
        verified,
        mirror_groups,
        agent,
        effective,
        None,
    );
    // One ranking pass serves both `results` and the pick decision.
    let ranked = rank_entries(index, &allowed, prompt, k.max(1), None);
    outcome.results = ranked
        .iter()
        .map(|s| (s.entry.name.clone(), s.score))
        .collect();
    // Silence precedence mirrors the hook (see CONTRACT.md).
    outcome.silent_reason = prompt_silence_reason(prompt).or_else(|| {
        if prompt_names_installed_skill(prompt, index) {
            Some("named_skill")
        } else if state & LOAD_RANKABLE == 0 {
            Some("building")
        } else if index.enabled_entries().is_empty() {
            Some("no_skills")
        } else {
            None
        }
    });
    if outcome.silent_reason.is_some() {
        return outcome;
    }
    // Reference-exact pick (minus the repeat window): only the
    // top-ranked allowed skill, only when it fires. Verified entries
    // were stamp-checked this prompt, so no still-exists check remains.
    let picked = ranked
        .first()
        .filter(|top| sneck_pick::rank::fires(top.fire));
    match picked {
        Some(scored) => outcome.pick = Some(scored.entry.name.clone()),
        None => outcome.silent_reason = Some("below_threshold"),
    }
    outcome
}

fn explain(args: &[std::ffi::OsString]) -> i32 {
    let flags = parse_flags(args);
    let Some(data) = flags.data else {
        write_stderr_line(USAGE);
        exit_now(2);
    };
    let agent = flags.agent.unwrap_or_else(|| "claude-code".to_owned());
    if !session::valid_agent(&agent) {
        write_stderr_line(&format!("sneck-pick explain: unknown agent {agent:?}"));
        exit_now(2);
    }
    // The fixed explain contract (CONTRACT.md): always exactly one JSON
    // object. Unreadable or non-UTF-8 stdin is treated as an empty
    // prompt rather than an error, so `sneck picker test` always gets a
    // parseable answer.
    let prompt: String = match read_stdin_limited(MAX_INPUT_BYTES) {
        Some(bytes) => std::str::from_utf8(&bytes).map_or_else(|_| String::new(), str::to_owned),
        None => String::new(),
    };
    let picker_dir = data.join("picker");
    let off = picker_is_off(&data);
    let effective = settings::load_effective(&agent, None);
    let blocked_reasons = effective.blocked_reasons.clone();
    let loaded = if off || is_symlink_path(&picker_dir) {
        None
    } else {
        load_or_build(&picker_dir, &agent, None, true)
    };
    let (index, verified, state, mirror_groups) = match loaded {
        Some(loaded) => (
            loaded.index,
            loaded.verified,
            loaded.state,
            loaded.mirror_groups,
        ),
        None => (None, Vec::new(), 0, Vec::new()),
    };
    let k = flags.k.unwrap_or(5).clamp(1, 5);
    let outcome = explain_outcome(
        &prompt,
        off,
        index.as_ref(),
        &verified,
        state,
        &mirror_groups,
        &effective,
        &agent,
        k,
    );
    let mut out: Vec<u8> = Vec::new();
    out.extend_from_slice(b"{\"pick\":");
    match &outcome.pick {
        Some(name) => write_json_string(&mut out, name),
        None => out.extend_from_slice(b"null"),
    }
    out.extend_from_slice(b",\"silentReason\":");
    match outcome.silent_reason {
        Some(code) => write_json_string(&mut out, code),
        None => out.extend_from_slice(b"null"),
    }
    out.extend_from_slice(b",\"results\":[");
    for (i, (name, score)) in outcome.results.iter().enumerate() {
        if i > 0 {
            out.push(b',');
        }
        out.extend_from_slice(b"{\"skill\":");
        write_json_string(&mut out, name);
        let shown = if score.is_finite() { *score } else { 0.0 };
        out.extend_from_slice(format!(",\"score\":{shown:.4}}}").as_bytes());
    }
    out.extend_from_slice(format!("],\"skills\":{}", outcome.skills).as_bytes());
    out.extend_from_slice(b",\"blockedReasons\":[");
    for (i, reason) in blocked_reasons.iter().enumerate() {
        if i > 0 {
            out.push(b',');
        }
        write_json_string(&mut out, reason);
    }
    out.extend_from_slice(b"]}\n");
    write_stdout(&out);
    exit_now(0)
}

/// `build` builds the index up front with no deadline (called by
/// `sneck picker install`); it reuses per-skill cache entries from any
/// previous partial index and reports what it built.
fn build_cmd(args: &[std::ffi::OsString]) -> i32 {
    let flags = parse_flags(args);
    let Some(data) = flags.data else {
        write_stderr_line(USAGE);
        exit_now(2);
    };
    let agent = flags.agent.unwrap_or_else(|| "claude-code".to_owned());
    if !session::valid_agent(&agent) {
        write_stderr_line(&format!("sneck-pick build: unknown agent {agent:?}"));
        exit_now(2);
    }
    let picker_dir = data.join("picker");
    if is_symlink_path(&picker_dir) {
        write_stderr_line("sneck-pick build: picker directory is a symlink");
        exit_now(1);
    }
    if let Some(loaded) = load_or_build(&picker_dir, &agent, None, true) {
        if loaded.state & LOAD_OVER_LIMIT != 0 {
            write_stderr_line(
                "sneck-pick build: too many skills: catalogue exceeds the 5000-skill limit; index unchanged",
            );
            exit_now(1);
        }
        if loaded.state & LOAD_TOO_LARGE != 0 {
            write_stderr_line(
                "sneck-pick build: index would exceed the 128 MiB byte cap; not saved",
            );
            exit_now(1);
        }
        if loaded.state & LOAD_DURABLE == 0 {
            write_stderr_line("sneck-pick build: index could not be saved");
            exit_now(1);
        }
        let Some(index) = loaded.index else {
            write_stderr_line("sneck-pick build: index could not be built");
            exit_now(1);
        };
        let rankable = loaded.state & LOAD_RANKABLE != 0;
        let total = index.enabled_entries().len();
        let built = index.built_entry_count();
        let line = format!(
            "{{\"builtSkills\":{built},\"totalSkills\":{total},\"complete\":{rankable}}}\n"
        );
        write_stdout(line.as_bytes());
        exit_now(0)
    } else {
        write_stderr_line("sneck-pick build: index could not be built");
        exit_now(1)
    }
}

/// `--self-check`: full validation of the saved index (entry contents
/// included), unlike the prompt path which trusts the cache checksum
/// and length checks. Prints one JSON object; exit 0 only when ok.
fn self_check(args: &[std::ffi::OsString]) -> i32 {
    fn json_opt<T: std::fmt::Display>(value: Option<T>) -> String {
        match value {
            Some(n) => n.to_string(),
            None => "null".to_owned(),
        }
    }
    let flags = parse_flags(args);
    let Some(data) = flags.data else {
        write_stderr_line(USAGE);
        exit_now(2);
    };
    let agent = flags.agent.unwrap_or_else(|| "claude-code".to_owned());
    if !session::valid_agent(&agent) {
        write_stderr_line(&format!("sneck-pick --self-check: unknown agent {agent:?}"));
        exit_now(2);
    }
    let (ok, info) = build::self_check_index(&data.join("picker"), &agent);
    let line = format!(
        "{{\"ok\":{},\"exists\":{},\"formatVersion\":{},\"skills\":{},\"builtSkills\":{},\"totalSkills\":{}}}\n",
        ok,
        info.exists,
        json_opt(info.format_version),
        json_opt(info.skills),
        json_opt(info.built_skills),
        json_opt(info.total_skills),
    );
    write_stdout(line.as_bytes());
    exit_now(i32::from(!ok))
}

fn index_info(args: &[std::ffi::OsString]) -> i32 {
    fn json_opt<T: std::fmt::Display>(value: Option<T>) -> String {
        match value {
            Some(n) => n.to_string(),
            None => "null".to_owned(),
        }
    }
    let flags = parse_flags(args);
    let Some(data) = flags.data else {
        write_stderr_line(USAGE);
        exit_now(2);
    };
    let agent = flags.agent.unwrap_or_else(|| "claude-code".to_owned());
    if !session::valid_agent(&agent) {
        write_stderr_line(&format!("sneck-pick index-info: unknown agent {agent:?}"));
        exit_now(2);
    }
    let info = build::index_info(&data.join("picker"), &agent);
    let problem = match info.problem {
        Some(code) => format!("\"{code}\""),
        None => "null".to_owned(),
    };
    let line = format!(
        "{{\"exists\":{},\"formatVersion\":{},\"skills\":{},\"builtSkills\":{},\"totalSkills\":{},\"builtAt\":{},\"fresh\":{},\"problem\":{},\"skillLimit\":{}}}\n",
        info.exists,
        json_opt(info.format_version),
        json_opt(info.skills),
        json_opt(info.built_skills),
        json_opt(info.total_skills),
        json_opt(info.built_at),
        json_opt(info.fresh),
        problem,
        info.skill_limit,
    );
    write_stdout(line.as_bytes());
    exit_now(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn silent_prompt_kinds() {
        for (prompt, expected) in [
            ("", Some("empty")),
            ("   \t\n ", Some("empty")),
            ("/pdf-tools make a pdf", Some("slash")),
            ("  /command", Some("slash")),
            ("$pdf-tools do it", Some("slash")),
            ("!ls -la", Some("slash")),
            ("make a pdf", None),
            ("héllo", None),
            (
                "<task-notification> do not use skills",
                Some("no_skills_request"),
            ),
            ("okay ! go ahead", Some("approval")),
            ("okay ! go ahead now", None),
        ] {
            assert_eq!(prompt_silence_reason(prompt), expected, "{prompt:?}");
        }
    }

    #[test]
    fn no_skills_phrases_and_near_misses() {
        for prompt in [
            "don't use any skills",
            "do not use skills here",
            "please do not use any skills for this",
            "without using skills, just answer",
            "work without using a skill",
            "never use skills",
            "don’t use skills",
        ] {
            assert_eq!(
                prompt_silence_reason(prompt),
                Some("no_skills_request"),
                "{prompt:?}"
            );
        }
        for prompt in [
            "no skills please",
            "no skill issues here",
            "no skills were loaded",
            "this needs no skill to run",
            "without skills the job is hard",
            "don't skip the skills section",
            "use the skills section",
            "a skillful answer please",
            "knowledge of skills is useful",
            "this has no weaknesses in skill handling",
            "make a pdf with skills",
            "skills are great",
        ] {
            assert_ne!(
                prompt_silence_reason(prompt),
                Some("no_skills_request"),
                "{prompt:?}"
            );
        }
    }

    #[test]
    fn whole_prompt_approvals_only() {
        for prompt in
            APPROVAL_PHRASES
                .into_iter()
                .chain(["Yes.", "  thanks  ", "Continue!", "LGTM"])
        {
            assert_eq!(
                prompt_silence_reason(prompt),
                Some("approval"),
                "{prompt:?}"
            );
        }
        for prompt in [
            "yes, and make a pdf",
            "thanks, now the report",
            "ok go ahead and make a pdf",
            "continue with the pdf",
            "do all of them now",
            "ja, bitte ein PDF",
            "great, now documents please",
            "",
        ] {
            assert_ne!(
                prompt_silence_reason(prompt),
                Some("approval"),
                "{prompt:?}"
            );
        }
    }

    #[test]
    fn host_message_tags() {
        assert!(prompt_is_host_message(
            "<task-notification>agent done</task-notification>"
        ));
        assert!(prompt_is_host_message(
            "  <system-reminder>be brief</system-reminder>"
        ));
        assert!(prompt_is_host_message("<command-name>/help</command-name>"));
        assert!(!prompt_is_host_message("explain <task-notification> tags"));
        assert!(!prompt_is_host_message("make a pdf"));
    }

    fn semantic_test_index(names_in: &[&str]) -> IndexFile {
        let mut sorted: Vec<&str> = names_in.to_vec();
        sorted.sort_unstable();
        let names: &[&str] = &sorted;
        let model = sneck_pick::semantic::Model::embedded().expect("model");
        let blobs: Vec<Vec<u8>> = names
            .iter()
            .map(|name| {
                sneck_pick::semantic::build_skill(model, name, "", "")
                    .expect("entry")
                    .as_bytes()
                    .to_vec()
            })
            .collect();
        let entries: Vec<sneck_pick::index::NewEntry<'_>> = names
            .iter()
            .zip(&blobs)
            .map(|(name, payload)| sneck_pick::index::NewEntry {
                name,
                dir_name: name,
                kind: sneck_pick::index::KIND_ENABLED,
                stamp: sneck_pick::index::FileStamp::ZERO,
                aux_stamp: sneck_pick::index::FileStamp::ZERO,
                content_hash: 0,
                payload,
            })
            .collect();
        let bytes = sneck_pick::index::build_file(&entries, true).expect("build file");
        IndexFile::load_from_bytes(bytes).expect("load")
    }

    #[test]
    fn named_skill_mentions() {
        let index = semantic_test_index(&["pdf-tools", "csv-clean"]);
        assert!(prompt_names_installed_skill(
            "use $pdf-tools for this",
            &index
        ));
        assert!(prompt_names_installed_skill("run /csv-clean now", &index));
        assert!(prompt_names_installed_skill(
            "try ($pdf-tools), thanks",
            &index
        ));
        assert!(prompt_names_installed_skill("已选 /pdf-tools。", &index));
        assert!(!prompt_names_installed_skill("make a pdf", &index));
        assert!(!prompt_names_installed_skill(
            "the $unknown-thing here",
            &index
        ));
        assert!(!prompt_names_installed_skill(
            "costs $5 and /usr/bin",
            &index
        ));
        // A longer token that merely starts with a skill name is not it.
        assert!(!prompt_names_installed_skill(
            "$pdf-tools-extra args",
            &index
        ));
    }

    #[test]
    #[allow(clippy::too_many_lines)] // one table of silence reasons
    fn explain_outcome_reasons_and_pick() {
        let index = semantic_test_index(&["pdf-tools", "csv-clean"]);
        let effective = sneck_pick::settings::Effective::default();
        let cases: &[(&str, bool, Option<&str>)] = &[
            ("make a pdf", true, Some("off")),
            ("", false, Some("empty")),
            ("   ", false, Some("empty")),
            ("/pdf-tools go", false, Some("slash")),
            ("$pdf-tools go", false, Some("slash")),
            ("!ls", false, Some("slash")),
            ("don't use any skills", false, Some("no_skills_request")),
            ("thanks", false, Some("approval")),
            ("<task-notification>done", false, Some("host_message")),
            ("use $pdf-tools please", false, Some("named_skill")),
            ("zzzqqq unknown", false, Some("below_threshold")),
        ];
        for (prompt, off, reason) in cases {
            let out = explain_outcome(
                prompt,
                *off,
                Some(&index),
                &[],
                LOAD_RANKABLE,
                &[],
                &effective,
                "claude-code",
                5,
            );
            assert_eq!(out.pick, None, "prompt={prompt:?}");
            assert_eq!(out.silent_reason, *reason, "prompt={prompt:?}");
        }
        // No index at all.
        let out = explain_outcome(
            "make a pdf",
            false,
            None,
            &[],
            0,
            &[],
            &effective,
            "claude-code",
            5,
        );
        assert_eq!(out.silent_reason, Some("no_skills"));
        assert_eq!(out.skills, 0);
        assert_eq!(out.results.len(), 0);
        // Incomplete index (complete=false file): the building reason,
        // after the named-skill check and before no_skills.
        let partial_entries: Vec<sneck_pick::index::NewEntry<'_>> = index
            .entries()
            .iter()
            .map(|e| sneck_pick::index::NewEntry {
                name: &e.name,
                dir_name: &e.dir_name,
                kind: e.kind,
                stamp: e.stamp,
                aux_stamp: e.aux_stamp,
                content_hash: e.content_hash,
                payload: index
                    .payload(index.entry_index_of(e).expect("index"))
                    .expect("payload"),
            })
            .collect();
        let partial_bytes =
            sneck_pick::index::build_file(&partial_entries, false).expect("partial file");
        let partial_index = IndexFile::load_from_bytes(partial_bytes).expect("partial index");
        assert!(!partial_index.complete());
        let out = explain_outcome(
            "make a pdf from this document",
            false,
            Some(&partial_index),
            &[],
            0,
            &[],
            &effective,
            "claude-code",
            5,
        );
        assert_eq!(out.silent_reason, Some("building"));
        assert_eq!(out.pick, None);
        assert_eq!(out.results.len(), 0);
        assert_eq!(out.skills, 2);
        let out = explain_outcome(
            "use $pdf-tools please",
            false,
            Some(&partial_index),
            &[],
            0,
            &[],
            &effective,
            "claude-code",
            5,
        );
        assert_eq!(out.silent_reason, Some("named_skill"));
        // Empty index.
        let empty_bytes = sneck_pick::index::build_file(&[], true).expect("empty file");
        let empty_index = IndexFile::load_from_bytes(empty_bytes).expect("empty index");
        let out = explain_outcome(
            "make a pdf",
            false,
            Some(&empty_index),
            &[],
            LOAD_RANKABLE,
            &[],
            &effective,
            "claude-code",
            5,
        );
        assert_eq!(out.silent_reason, Some("no_skills"));
        assert_eq!(out.skills, 0);
    }

    #[test]
    fn explain_outcome_picks_like_hook_without_session() {
        // Build a real index over real folders so verification passes.
        let base =
            std::env::temp_dir().join(format!("sneck-pick-explain-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        let folder = base.join("skills");
        let dir = folder.join("pdf-tools");
        std::fs::create_dir_all(&dir).expect("dir");
        std::fs::write(
            dir.join("SKILL.md"),
            "---\nname: pdf-tools\ndescription: Make PDF files\n---\npdf body\n",
        )
        .expect("write");
        let (index, _) =
            sneck_pick::build::build_index(std::slice::from_ref(&folder), "claude-code", None)
                .expect("build");
        let enumerated =
            sneck_pick::build::enumerate(std::slice::from_ref(&folder), "claude-code", None)
                .expect("enumerate")
                .0;
        let verified = sneck_pick::build::verify_current(&index, &enumerated).expect("verified");
        let effective = sneck_pick::settings::Effective::default();
        let out = explain_outcome(
            "make a pdf please",
            false,
            Some(&index),
            &verified,
            LOAD_RANKABLE,
            &[],
            &effective,
            "claude-code",
            5,
        );
        assert_eq!(out.pick.as_deref(), Some("pdf-tools"));
        assert_eq!(out.silent_reason, None);
        assert_eq!(out.skills, 1);
        assert_eq!(out.results[0].0, "pdf-tools");
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn a_forced_panic_is_caught_and_maps_to_hook_exit_zero() {
        // Proof the release profile needs: panic = "unwind" so
        // catch_unwind works, and the hook wrapper turns any panic into
        // exit 0. (With panic = "abort" a hook panic would exit
        // non-zero.) The panic message itself is suppressed by the
        // installed hook outside debug mode.
        let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            panic!("forced for the hook panic test");
        }));
        assert!(outcome.is_err());
        assert_eq!(exit_code_for_panic(true), 0);
        assert_eq!(exit_code_for_panic(false), 1);
    }
}
