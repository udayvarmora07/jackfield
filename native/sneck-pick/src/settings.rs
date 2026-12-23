//! The agents' own off switches, interpreted the way Sneck already
//! interprets them in `sneck/native_state.py` and
//! `sneck/hygiene_claude.py`:
//!
//! - Claude Code: `skillOverrides` in the user settings file
//!   (`$CLAUDE_CONFIG_DIR/settings.json` or `~/.claude/settings.json`)
//!   overlaid by the managed settings file when readable, with values
//!   `off` and `user-invocable-only` switching a skill off for automatic
//!   use (`on` and `name-only` do not), plus `permissions.deny` entries
//!   `Skill(name)` and a bare `Skill` denying everything.
//! - Codex: `[[skills.config]]` entries in `$CODEX_HOME/config.toml`
//!   (default `~/.codex/config.toml`) with exactly one of `path`/`name`
//!   and a boolean `enabled`, last match wins; and per-skill
//!   `agents/openai.yaml` `policy.allow_implicit_invocation: false`.
//!
//! JSON is read with the strict parser in `json.rs` (duplicate keys are
//! rejected, as in the Python loaders). TOML and the one YAML key get
//! only the narrow readers described below. Anything present but not
//! understood blocks every skill it could concern: for a whole-file
//! problem that means no suggestion at all, for one skill's
//! `openai.yaml` it means that skill is skipped.

use std::collections::{HashMap, HashSet};
use std::io::Read;
use std::path::{Path, PathBuf};

use crate::Deadline;
use crate::index::{FileStamp, stamp_from};
use crate::json::{JsonValue, parse_json_value};
use crate::roots;

/// Largest agent settings file read, in bytes (mirrors the Python cap).
pub const MAX_CONFIG_BYTES: usize = 1024 * 1024;
/// Largest Codex `agents/openai.yaml` read, in bytes (mirrors Python).
pub const MAX_CODEX_METADATA_BYTES: usize = 64 * 1024;
const MAX_RULES: usize = 10_000;
const MAX_CODEX_ENTRIES: usize = 1_000;
const MAX_PATTERN_CHARS: usize = 512;
const CLAUDE_ALLOWED_OVERRIDES: [&str; 4] = ["on", "name-only", "user-invocable-only", "off"];

/// One selector of a Codex `[[skills.config]]` entry.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CodexSelector {
    Name(String),
    Path(PathBuf),
}

/// One Codex `skills.config` decision, in file order. A `Block` is an
/// entry that could not be fully read: it blocks only the skills its
/// readable selectors concern, and the last matching decision wins.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CodexDecision {
    Rule {
        selector: CodexSelector,
        enabled: bool,
    },
    Block {
        selectors: Vec<CodexSelector>,
        reason: String,
    },
}

/// The effective off switches for one agent at one moment.
#[derive(Debug, Default)]
pub struct Effective {
    /// A settings file was present but could not be understood: stay
    /// silent for every skill.
    pub block_all: bool,
    /// A bare `Skill` deny rule: stay silent for every skill.
    pub deny_all: bool,
    /// Skill names switched off by `skillOverrides`.
    pub claude_off: HashSet<String>,
    /// Raw `Skill(...)` deny specifiers from `permissions.deny`, matched
    /// per Claude Code's documented syntax (see `skill_deny_matches`).
    pub claude_deny_patterns: Vec<String>,
    /// Codex `skills.config` decisions, in file order.
    pub codex_decisions: Vec<CodexDecision>,
    /// Human-readable reasons for blocked skills, reported through
    /// `SNECK_PICK_DEBUG` and `explain`. Policy is read fresh on every
    /// prompt and never cached in the index.
    pub blocked_reasons: Vec<String>,
    overrides: HashMap<String, String>,
    /// Merged `strictPluginOnlyCustomization` state across managed
    /// files in merge order (see `apply_strict_plugin_only`):
    /// skills/hooks locks union across array values, a later scalar
    /// replaces the whole state, and an unreadable value sticks
    /// until a later valid value replaces it. Bitfield:
    /// 1 = skills locked, 2 = hooks locked, 4 = unreadable,
    /// 8 = current state came from an array (next array unions).
    strict_state: u8,
}

/// Reads a regular file with a byte cap and an optional deadline. The
/// file type is checked before opening (a FIFO settings file must not
/// hang the hook) and again on the opened handle. Symlinks are
/// followed intentionally: agent settings are commonly deployed as
/// links (Claude Code reads a managed file through a symlink), unlike
/// the index and session files, which refuse them.
fn read_regular_capped(path: &Path, cap: usize, deadline: Option<Deadline>) -> Option<Vec<u8>> {
    let metadata = std::fs::metadata(path).ok()?;
    if !metadata.is_file() {
        return None;
    }
    let mut file = std::fs::File::open(path).ok()?;
    let opened = file.metadata().ok()?;
    if !opened.is_file() {
        return None;
    }
    if deadline.is_some_and(|d| d.expired()) {
        return None;
    }
    // One sized read from the stat'ed length (checked against the cap
    // first), instead of a chunk loop. A file that grew since the stat
    // is cut at the stat'ed size here; policy is re-read next prompt.
    let len = usize::try_from(opened.len()).ok()?;
    if len > cap {
        return None;
    }
    let mut bytes = vec![0u8; len];
    file.read_exact(&mut bytes).ok()?;
    Some(bytes)
}

fn env_path<F: Fn(&str) -> Option<std::ffi::OsString>>(env: &F, key: &str) -> Option<PathBuf> {
    // Relative values are ignored (treated as unset) so a project's
    // cwd cannot steer config lookup into the project itself.
    env(key)
        .filter(|v| !v.is_empty())
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
}

/// The managed Claude Code settings file for this platform, when one is
/// defined; it is read only when it exists and is readable. Location
/// per Claude Code's docs
/// (<https://code.claude.com/docs/en/managed-settings#place-the-file-on-each-machine>):
/// `managed-settings.json` in the OS system directory —
/// `/Library/Application Support/ClaudeCode/` on macOS,
/// `/etc/claude-code/` on Linux/WSL, and
/// `C:\Program Files\ClaudeCode\` on Windows. The legacy Windows
/// `C:\ProgramData\ClaudeCode\` path is explicitly not read by
/// Claude Code, so it is not read here either.
#[must_use]
pub fn managed_settings_path() -> Option<PathBuf> {
    #[cfg(target_os = "linux")]
    {
        Some(PathBuf::from("/etc/claude-code/managed-settings.json"))
    }
    #[cfg(target_os = "macos")]
    {
        Some(PathBuf::from(
            "/Library/Application Support/ClaudeCode/managed-settings.json",
        ))
    }
    #[cfg(target_os = "windows")]
    {
        Some(PathBuf::from(
            r"C:\Program Files\ClaudeCode\managed-settings.json",
        ))
    }
    #[cfg(not(any(target_os = "linux", target_os = "macos", target_os = "windows")))]
    {
        None
    }
}

/// Candidate settings files for one agent, in overlay order (user first,
/// managed last for Claude Code).
#[must_use]
pub fn candidate_files(agent: &str) -> Vec<PathBuf> {
    candidate_files_with(agent, &|key| std::env::var_os(key)).0
}

/// The managed-settings files among the candidates for `agent`
/// (the managed file plus its `managed-settings.d` drop-ins), in
/// merge order. Keys Claude Code reads only from managed sources
/// (such as `strictPluginOnlyCustomization`) count only in these.
#[must_use]
pub fn managed_candidate_files(agent: &str) -> Vec<PathBuf> {
    candidate_files_with(agent, &|key| std::env::var_os(key)).1
}

#[must_use]
pub fn candidate_files_with<F: Fn(&str) -> Option<std::ffi::OsString>>(
    agent: &str,
    env: &F,
) -> (Vec<PathBuf>, Vec<PathBuf>, bool) {
    candidate_files_with_managed(agent, env, managed_settings_path())
}

/// [`candidate_files_with`] with an explicit managed-settings path
/// (injected by tests). The boolean is true when a
/// `managed-settings.d` directory exists but could not be read —
/// that must fail closed, never count as empty.
fn candidate_files_with_managed<F: Fn(&str) -> Option<std::ffi::OsString>>(
    agent: &str,
    env: &F,
    managed_path: Option<PathBuf>,
) -> (Vec<PathBuf>, Vec<PathBuf>, bool) {
    let mut files = Vec::new();
    let mut managed_files: Vec<PathBuf> = Vec::new();
    let mut dropin_unreadable = false;
    match agent {
        "claude-code" => {
            if let Some(config_dir) = env_path(env, "CLAUDE_CONFIG_DIR") {
                files.push(config_dir.join("settings.json"));
            } else if let Some(home) = roots::home_dir_with(env) {
                files.push(home.join(".claude").join("settings.json"));
            }
            if let Some(managed) = managed_path {
                files.push(managed.clone());
                managed_files.push(managed.clone());
                // Drop-in files next to the managed file, merged by
                // Claude Code after it in alphabetical order (same
                // docs page, "Split a file-based policy across
                // teams"): `managed-settings.d/*.json`, non-hidden.
                // A drop-in directory that exists but cannot be read
                // fails closed (item 13), never counts as empty.
                if let Some(dir) = managed.parent().map(|p| p.join("managed-settings.d")) {
                    match std::fs::read_dir(&dir) {
                        Ok(read_dir) => {
                            let entries: Vec<_> = read_dir.collect();
                            if entries.iter().any(Result::is_err) {
                                dropin_unreadable = true;
                            }
                            let mut dropins: Vec<PathBuf> = entries
                                .into_iter()
                                .filter_map(Result::ok)
                                .map(|e| e.path())
                                .filter(|p| {
                                    p.extension().is_some_and(|ext| ext == "json")
                                        && p.file_name()
                                            .is_some_and(|n| !n.to_string_lossy().starts_with('.'))
                                })
                                .collect();
                            dropins.sort();
                            dropins.truncate(128);
                            managed_files.extend(dropins.iter().cloned());
                            files.extend(dropins);
                        }
                        Err(_) => {
                            if std::fs::symlink_metadata(&dir).is_ok() {
                                dropin_unreadable = true;
                            }
                        }
                    }
                }
            }
        }
        "codex" => {
            if let Some(codex_home) = env_path(env, "CODEX_HOME") {
                files.push(codex_home.join("config.toml"));
            } else if let Some(home) = roots::home_dir_with(env) {
                files.push(home.join(".codex").join("config.toml"));
            }
        }
        _ => {}
    }
    (files, managed_files, dropin_unreadable)
}

/// Loads the effective settings for `agent` from its real files.
#[must_use]
pub fn load_effective(agent: &str, deadline: Option<Deadline>) -> Effective {
    let (files, managed_files, dropin_unreadable) =
        candidate_files_with(agent, &|key| std::env::var_os(key));
    load_effective_for_files_with_dropin_state(
        agent,
        &files,
        &managed_files,
        dropin_unreadable,
        deadline,
    )
}

/// Loads the effective settings from an explicit file list (tests pass
/// temp files here). Files that do not exist are skipped; a file that
/// exists but cannot be read or understood sets `block_all`.
#[must_use]
pub fn load_effective_for_files(
    agent: &str,
    files: &[PathBuf],
    deadline: Option<Deadline>,
) -> Effective {
    load_effective_for_files_with_dropin_state(agent, files, &[], false, deadline)
}

/// [`load_effective_for_files`] where one of the files is treated
/// as a managed-settings file (tests inject a temp managed file;
/// production identifies managed files by their real locations).
#[cfg(test)]
fn load_effective_for_files_managed(
    agent: &str,
    files: &[PathBuf],
    managed: Option<&Path>,
    deadline: Option<Deadline>,
) -> Effective {
    let managed_files: Vec<PathBuf> = managed.map_or_else(Vec::new, |m| vec![m.to_path_buf()]);
    load_effective_for_files_with_dropin_state(agent, files, &managed_files, false, deadline)
}

/// [`load_effective_for_files`] plus the managed drop-in directory
/// state: when it exists but could not be read, Claude skills are
/// blocked fail-closed with a reason.
fn load_effective_for_files_with_dropin_state(
    agent: &str,
    files: &[PathBuf],
    managed_files: &[PathBuf],
    dropin_unreadable: bool,
    deadline: Option<Deadline>,
) -> Effective {
    let mut effective = Effective {
        ..Effective::default()
    };
    match agent {
        "claude-code" => {
            for path in files {
                let is_managed = managed_files.contains(path);
                effective.apply_claude_file(path, deadline, is_managed);
            }
            if effective.strict_state & 4 != 0 {
                effective.fail_closed(
                    "managed settings have strictPluginOnlyCustomization that could not be read; all skills blocked".to_owned(),
                );
            } else if effective.strict_state & 1 != 0 {
                effective.fail_closed(
                    "managed settings lock skills to plugins (strictPluginOnlyCustomization); all skills blocked".to_owned(),
                );
            } else if effective.strict_state & 2 != 0 {
                effective.blocked_reasons.push(
                    "managed settings lock hooks to plugins (strictPluginOnlyCustomization: hooks); Claude Code ignores user hooks".to_owned(),
                );
            }
            effective.claude_off.extend(
                effective
                    .overrides
                    .iter()
                    .filter(|(_, v)| *v == "off" || *v == "user-invocable-only")
                    .map(|(k, _)| k.clone()),
            );
        }
        "codex" => {
            if let Some(path) = files.first() {
                effective.apply_codex_file(path, deadline);
            }
        }
        _ => {
            effective.block_all = true;
        }
    }
    if dropin_unreadable && agent == "claude-code" {
        effective.fail_closed(
            "managed-settings.d exists but could not be read; all skills blocked".to_owned(),
        );
    }
    effective
}

fn object_get<'a>(object: &'a [(String, JsonValue)], key: &str) -> Option<&'a JsonValue> {
    object.iter().find(|(k, _)| k == key).map(|(_, v)| v)
}

impl Effective {
    fn fail_closed(&mut self, reason: String) {
        self.block_all = true;
        self.blocked_reasons.push(reason);
    }

    /// `strictPluginOnlyCustomization` from a managed settings file
    /// (Claude Code reads this key only from managed sources):
    /// `true` or an array containing "skills" blocks user/project
    /// skills; an array containing "hooks" is reported (Claude Code
    /// ignores user hooks then) without blocking skills here; any
    /// other shape, unknown entry, or duplicate key fails closed.
    fn apply_strict_plugin_only(&mut self, root: &[(String, JsonValue)], _path: &Path) {
        let occurrences: Vec<&JsonValue> = root
            .iter()
            .filter(|(k, _)| k == "strictPluginOnlyCustomization")
            .map(|(_, v)| v)
            .collect();
        if occurrences.is_empty() {
            return;
        }
        // State bits: 1 = skills, 2 = hooks, 4 = unreadable,
        // 8 = current state came from an array.
        if occurrences.len() > 1 {
            self.strict_state = 4;
            return;
        }
        match occurrences[0] {
            JsonValue::Bool(true) => {
                // A later scalar replaces the whole earlier value.
                self.strict_state = 1 | 2;
            }
            JsonValue::Bool(false) => {
                self.strict_state = 0;
            }
            JsonValue::Array(items) => {
                let mut bits: u8 = 8;
                for item in items {
                    match item {
                        JsonValue::Str(name) if name == "skills" => bits |= 1,
                        JsonValue::Str(name) if name == "hooks" => bits |= 2,
                        JsonValue::Str(name) if name == "agents" || name == "mcp" => {}
                        _ => bits = 4,
                    }
                }
                if bits & 4 != 0 {
                    self.strict_state = 4;
                } else if self.strict_state & 8 != 0 {
                    // Array + array unions (Claude Code combines list
                    // entries across managed files, duplicates removed).
                    self.strict_state |= bits;
                } else {
                    // Type change (or first value): replace wholesale.
                    self.strict_state = bits;
                }
            }
            _ => {
                self.strict_state = 4;
            }
        }
    }

    // One linear pass over the two setting shapes (skillOverrides, then
    // permissions.deny) in a single file.
    #[allow(clippy::too_many_lines)]
    fn apply_claude_file(&mut self, path: &Path, deadline: Option<Deadline>, is_managed: bool) {
        if std::fs::symlink_metadata(path).is_err() {
            return; // absent is not an error
        }
        let Some(bytes) = read_regular_capped(path, MAX_CONFIG_BYTES, deadline) else {
            self.fail_closed(format!(
                "claude settings {} could not be read; all skills blocked",
                path.display()
            ));
            return;
        };
        let Ok(text) = std::str::from_utf8(&bytes) else {
            self.fail_closed(format!(
                "claude settings {} is not valid UTF-8; all skills blocked",
                path.display()
            ));
            return;
        };
        let Some(JsonValue::Object(root)) = parse_json_value(text.as_bytes()) else {
            self.fail_closed(format!(
                "claude settings {} could not be parsed; all skills blocked",
                path.display()
            ));
            return;
        };
        if is_managed {
            // Recorded, not acted on: the decision is made once
            // after every managed file has been merged (item 3).
            self.apply_strict_plugin_only(&root, path);
        }
        if let Some(overrides) = object_get(&root, "skillOverrides") {
            match overrides {
                JsonValue::Object(map)
                    if map.len() <= MAX_RULES
                        && map.iter().all(|(k, v)| {
                            k.chars().count() <= MAX_PATTERN_CHARS
                                && matches!(v, JsonValue::Str(s) if CLAUDE_ALLOWED_OVERRIDES.contains(&s.as_str()))
                        }) =>
                {
                    for (name, value) in map {
                        if let JsonValue::Str(value) = value {
                            self.overrides.insert(name.clone(), value.clone());
                        }
                    }
                }
                _ => {
                    self.fail_closed(format!(
                        "claude settings {} has skillOverrides that could not be read; all skills blocked",
                        path.display()
                    ));
                    return;
                }
            }
        }
        if let Some(permissions) = object_get(&root, "permissions") {
            match permissions {
                JsonValue::Object(perms) => {
                    if let Some(deny) = object_get(perms, "deny") {
                        match deny {
                            JsonValue::Array(items)
                                if items.len() <= MAX_RULES
                                    && items.iter().all(|i| {
                                        matches!(i, JsonValue::Str(s) if s.chars().count() <= MAX_PATTERN_CHARS)
                                    }) =>
                            {
                                for item in items {
                                    let JsonValue::Str(rule) = item else {
                                        continue;
                                    };
                                    if rule == "Skill" {
                                        self.deny_all = true;
                                        self.blocked_reasons.push(format!(
                                            "claude settings {} denies all skills (Skill)",
                                            path.display()
                                        ));
                                    } else if let Some(rest) = rule.strip_prefix("Skill(") {
                                        match rest.strip_suffix(')') {
                                            Some(inner)
                                                if !inner.trim().is_empty()
                                                    && !inner.contains('(')
                                                    && !inner.contains(')') =>
                                            {
                                                self.claude_deny_patterns
                                                    .push(inner.trim().to_owned());
                                            }
                                            _ => {
                                                self.fail_closed(format!(
                                                    "claude settings {} has a Skill deny rule that could not be read; all skills blocked",
                                                    path.display()
                                                ));
                                                return;
                                            }
                                        }
                                    }
                                }
                            }
                            _ => {
                                self.fail_closed(format!(
                                    "claude settings {} has permissions.deny that could not be read; all skills blocked",
                                    path.display()
                                ));
                            }
                        }
                    }
                }
                _ => {
                    self.fail_closed(format!(
                        "claude settings {} has permissions that could not be read; all skills blocked",
                        path.display()
                    ));
                }
            }
        }
    }

    fn apply_codex_file(&mut self, path: &Path, deadline: Option<Deadline>) {
        if std::fs::symlink_metadata(path).is_err() {
            return;
        }
        let Some(bytes) = read_regular_capped(path, MAX_CONFIG_BYTES, deadline) else {
            self.fail_closed(format!(
                "codex config {} could not be read; all skills blocked",
                path.display()
            ));
            return;
        };
        let Ok(text) = std::str::from_utf8(&bytes) else {
            self.fail_closed(format!(
                "codex config {} is not valid UTF-8; all skills blocked",
                path.display()
            ));
            return;
        };
        let parsed = parse_codex_config(text);
        self.codex_decisions.extend(parsed.decisions);
        self.blocked_reasons.extend(parsed.reasons);
        if parsed.block_all {
            self.block_all = true;
        }
    }

    /// Whether this skill may be suggested under the effective settings.
    /// For Codex this also consults the skill's `agents/openai.yaml`.
    #[must_use]
    pub fn allows_skill(
        &self,
        agent: &str,
        name: &str,
        document: &Path,
        skill_dir: &Path,
        deadline: Option<Deadline>,
    ) -> bool {
        if self.block_all || self.deny_all {
            return false;
        }
        if self.claude_off.contains(name) {
            return false;
        }
        if agent == "claude-code" && !self.claude_deny_patterns.is_empty() {
            let dir_name = skill_dir.file_name().and_then(|n| n.to_str()).unwrap_or("");
            if self
                .claude_deny_patterns
                .iter()
                .any(|pattern| skill_deny_matches(pattern, name, dir_name))
            {
                return false;
            }
        }
        if agent == "codex" {
            let document_real = realpathish(document);
            let mut matched: Option<bool> = None;
            for decision in &self.codex_decisions {
                match decision {
                    CodexDecision::Rule { selector, enabled }
                        if selector_matches(selector, name, &document_real) =>
                    {
                        matched = Some(*enabled);
                    }
                    CodexDecision::Block { selectors, .. }
                        if selectors
                            .iter()
                            .any(|s| selector_matches(s, name, &document_real)) =>
                    {
                        matched = Some(false);
                    }
                    _ => {}
                }
            }
            if matched == Some(false) {
                return false;
            }
            if openai_yaml_state(skill_dir, deadline) != OpenaiState::Allowed {
                return false;
            }
        }
        true
    }
}

/// Whether one Claude Code `Skill(...)` deny specifier blocks a skill
/// loaded as `name` from directory `dir_name`. Implements the
/// documented syntax (<https://code.claude.com/docs/en/permissions>
/// "Use specifiers for fine-grained control" and
/// <https://code.claude.com/docs/en/skills#restrict-claude-code-skill-access>):
/// `Skill(name)` is an exact match, `*` inside the value is a wildcard
/// matching any sequence, `Skill(name *)` matches the named skill
/// invoked with any arguments, and `Skill(skill:name)` matches the
/// skill under any of its names (here: load name or directory name).
fn skill_deny_matches(pattern: &str, name: &str, dir_name: &str) -> bool {
    if let Some(rest) = pattern.strip_prefix("skill:") {
        let target = rest.trim();
        return glob_match(target, name) || glob_match(target, dir_name);
    }
    if let Some(prefix) = pattern.strip_suffix(" *") {
        return glob_match(prefix.trim(), name);
    }
    glob_match(pattern, name)
}

/// Anchored glob match where `*` matches any (possibly empty)
/// sequence of characters; every other character is literal.
fn glob_match(pattern: &str, text: &str) -> bool {
    let pattern: Vec<char> = pattern.chars().collect();
    let text: Vec<char> = text.chars().collect();
    let (mut p, mut t) = (0usize, 0usize);
    let (mut star_p, mut star_t) = (usize::MAX, 0usize);
    while t < text.len() {
        if p < pattern.len() && pattern[p] == text[t] {
            p += 1;
            t += 1;
        } else if p < pattern.len() && pattern[p] == '*' {
            star_p = p;
            star_t = t;
            p += 1;
        } else if star_p != usize::MAX {
            p = star_p + 1;
            star_t += 1;
            t = star_t;
        } else {
            return false;
        }
    }
    while p < pattern.len() && pattern[p] == '*' {
        p += 1;
    }
    p == pattern.len()
}

fn selector_matches(selector: &CodexSelector, name: &str, document_real: &Path) -> bool {
    match selector {
        CodexSelector::Name(rule_name) => rule_name == name,
        CodexSelector::Path(path) => path == document_real,
    }
}

/// Lexical-ish real path: canonicalizes when the path exists, otherwise
/// absolutizes and normalizes `.`/`..` without touching the file system.
/// Used only to compare a Codex `path` selector with a skill document.
#[must_use]
pub fn realpathish(path: &Path) -> PathBuf {
    if let Ok(canonical) = std::fs::canonicalize(path) {
        return canonical;
    }
    let absolute = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()
            .unwrap_or_else(|_| PathBuf::from("."))
            .join(path)
    };
    roots::normalize_absolute(&absolute)
}

fn expand_user(value: &str) -> Option<PathBuf> {
    if value == "~" {
        return roots::home_dir();
    }
    if let Some(rest) = value.strip_prefix("~/") {
        return roots::home_dir()
            .map(|home| home.join(rest.replace('/', std::path::MAIN_SEPARATOR_STR)));
    }
    if value.starts_with('~') {
        return None; // ~user is not resolved by the narrow reader
    }
    Some(PathBuf::from(value))
}

/// The result of parsing a Codex `config.toml` narrowly: decisions in
/// file order, whether anything unreadable concerns every skill, and
/// human-readable reasons for the blocked skills.
struct CodexParse {
    decisions: Vec<CodexDecision>,
    block_all: bool,
    reasons: Vec<String>,
}

fn readable_name(token: &str) -> Option<String> {
    let name = parse_toml_string(token).ok()?;
    if name.is_empty() || name.chars().count() > MAX_PATTERN_CHARS || name.contains('\0') {
        return None;
    }
    Some(name)
}

fn readable_path(token: &str) -> Option<PathBuf> {
    let raw = parse_toml_string(token).ok()?;
    if raw.is_empty() || raw.chars().count() > MAX_PATTERN_CHARS || raw.contains('\0') {
        return None;
    }
    let expanded = expand_user(&raw)?;
    if !expanded.is_absolute() {
        return None;
    }
    Some(realpathish(&expanded))
}

/// Turns one collected entry into a decision. A fully readable entry is
/// a rule; anything else blocks only the skills its readable selectors
/// concern, or everything when no selector could be read.
fn entry_decision(entry: &[(String, String)], force_bad: bool, index: usize, out: &mut CodexParse) {
    let get = |key: &str| entry.iter().find(|(k, _)| k == key).map(|(_, v)| v.clone());
    let mut selectors: Vec<CodexSelector> = Vec::new();
    let mut unreadable_selector = false;
    if let Some(token) = get("path") {
        match readable_path(&token) {
            Some(path) => selectors.push(CodexSelector::Path(path)),
            None => unreadable_selector = true,
        }
    }
    if let Some(token) = get("name") {
        match readable_name(&token) {
            Some(name) => selectors.push(CodexSelector::Name(name)),
            None => unreadable_selector = true,
        }
    }
    let selector_keys = usize::from(get("path").is_some()) + usize::from(get("name").is_some());
    let enabled = match get("enabled").as_deref() {
        Some("true") => Some(true),
        Some("false") => Some(false),
        _ => None,
    };
    if !force_bad
        && !unreadable_selector
        && selector_keys == 1
        && selectors.len() == 1
        && let Some(enabled) = enabled
    {
        let selector = selectors.into_iter().next().expect("one selector");
        out.decisions
            .push(CodexDecision::Rule { selector, enabled });
        return;
    }
    let why = if force_bad {
        "entry is malformed"
    } else if enabled.is_none() {
        "enabled is missing or not a boolean"
    } else if unreadable_selector {
        "selector could not be read"
    } else {
        "selector count is not exactly one"
    };
    let reason =
        format!("codex config entry {index} could not be read ({why}); affected skill blocked");
    out.reasons.push(reason.clone());
    if selectors.is_empty() {
        out.block_all = true;
    } else {
        out.decisions
            .push(CodexDecision::Block { selectors, reason });
    }
}

/// Net `[`/`]` depth delta of a text fragment, respecting single-line
/// strings. Used to accumulate a multi-line inline array value.
fn bracket_delta(text: &str) -> i32 {
    let chars: Vec<char> = text.chars().collect();
    let mut depth = 0i32;
    let mut quote: Option<char> = None;
    let mut i = 0usize;
    while i < chars.len() {
        let c = chars[i];
        if let Some(q) = quote {
            if q == '"' && c == '\\' {
                i += 2;
                continue;
            }
            if c == q {
                quote = None;
            }
        } else if c == '"' || c == '\'' {
            quote = Some(c);
        } else if c == '[' {
            depth += 1;
        } else if c == ']' {
            depth -= 1;
        }
        i += 1;
    }
    depth
}

/// Parses a simple inline array of tables, the `[skills] config = [...]`
/// form: `[{path = "...", enabled = false}, ...]`. Values stored in the
/// returned entries are raw TOML tokens, exactly as the line parser
/// stores them, so [`entry_decision`] handles both forms identically.
fn parse_inline_codex_array(text: &str) -> Result<Vec<Vec<(String, String)>>, ()> {
    let chars: Vec<char> = text.chars().collect();
    let mut pos = 0usize;
    let skip_ws = |pos: &mut usize| {
        while chars.get(*pos).is_some_and(|c| c.is_whitespace()) {
            *pos += 1;
        }
    };
    skip_ws(&mut pos);
    if chars.get(pos) != Some(&'[') {
        return Err(());
    }
    pos += 1;
    let mut entries: Vec<Vec<(String, String)>> = Vec::new();
    loop {
        skip_ws(&mut pos);
        match chars.get(pos) {
            Some(']') => {
                pos += 1;
                break;
            }
            Some(',') => {
                pos += 1;
            }
            Some('{') => {
                pos += 1;
                let mut entry: Vec<(String, String)> = Vec::new();
                loop {
                    skip_ws(&mut pos);
                    match chars.get(pos) {
                        Some('}') => {
                            pos += 1;
                            break;
                        }
                        Some(',') => {
                            pos += 1;
                            continue;
                        }
                        _ => {}
                    }
                    // Key: bare or quoted.
                    let key = if let Some('"' | '\'') = chars.get(pos) {
                        let (value, next) = scan_toml_string(&chars, pos).ok_or(())?;
                        pos = next;
                        value
                    } else {
                        let start = pos;
                        while chars
                            .get(pos)
                            .is_some_and(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
                        {
                            pos += 1;
                        }
                        if pos == start {
                            return Err(());
                        }
                        chars[start..pos].iter().collect()
                    };
                    skip_ws(&mut pos);
                    if chars.get(pos) != Some(&'=') {
                        return Err(());
                    }
                    pos += 1;
                    skip_ws(&mut pos);
                    // Value: a quoted string token (kept raw) or a bare
                    // token up to a separator.
                    let value_start = pos;
                    if let Some('"' | '\'') = chars.get(pos) {
                        let (_, next) = scan_toml_string(&chars, pos).ok_or(())?;
                        pos = next;
                    } else {
                        while chars
                            .get(pos)
                            .is_some_and(|c| !matches!(c, ',' | '}' | ']') && !c.is_whitespace())
                        {
                            pos += 1;
                        }
                        if pos == value_start {
                            return Err(());
                        }
                    }
                    let value: String = chars[value_start..pos].iter().collect();
                    if entry.iter().any(|(k, _)| *k == key) {
                        return Err(());
                    }
                    entry.push((key, value));
                }
                entries.push(entry);
            }
            _ => return Err(()),
        }
    }
    skip_ws(&mut pos);
    if pos != chars.len() {
        return Err(());
    }
    Ok(entries)
}

/// Normalizes a TOML table-header name: splits on dots outside
/// quotes, trims spaces around segments, and unquotes quoted
/// segments (`[[ skills . config ]]` and `[["skills".config]]` are
/// the same header as `[[skills.config]]`). `None` when the header
/// does not parse (empty segment, bad bare key, bad string).
fn normalize_table_header(inner: &str) -> Option<String> {
    let mut segments: Vec<String> = Vec::new();
    let mut current = String::new();
    let mut quote: Option<char> = None;
    let mut chars = inner.chars().peekable();
    while let Some(c) = chars.next() {
        if let Some(q) = quote {
            current.push(c);
            if q == '"' && c == '\\' {
                if let Some(next) = chars.next() {
                    current.push(next);
                }
            } else if c == q {
                quote = None;
            }
            continue;
        }
        match c {
            '"' | '\'' => {
                quote = Some(c);
                current.push(c);
            }
            '.' => {
                segments.push(std::mem::take(&mut current));
            }
            _ => current.push(c),
        }
    }
    if quote.is_some() {
        return None;
    }
    segments.push(current);
    let mut normalized: Vec<String> = Vec::new();
    for raw in &segments {
        let segment = raw.trim();
        if segment.is_empty() {
            return None;
        }
        if segment.starts_with('"') || segment.starts_with('\'') {
            normalized.push(parse_toml_string(segment).ok()?);
        } else {
            if !segment
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
            {
                return None;
            }
            normalized.push(segment.to_owned());
        }
    }
    Some(normalized.join("."))
}

/// Parses the narrow `[[skills.config]]` subset of a Codex `config.toml`,
/// plus the simple inline `[skills] config = [...]` form. Unrelated
/// tables and keys are ignored; full TOML validity of unrelated sections
/// is not checked. A malformed entry blocks only the skills its readable
/// selectors concern; `block_all` is reserved for problems whose affected
/// skills cannot be identified at all.
#[allow(clippy::too_many_lines)]
fn parse_codex_config(text: &str) -> CodexParse {
    #[derive(PartialEq)]
    enum Where {
        Other,
        Skills,
        Entry,
    }
    let cleaned = clean_multiline_strings(text);
    let lines: Vec<String> = cleaned
        .lines()
        .map(|l| strip_toml_comment(l).to_owned())
        .collect();
    let mut out = CodexParse {
        decisions: Vec::new(),
        block_all: false,
        reasons: Vec::new(),
    };
    let mut where_ = Where::Other;
    let mut current: Vec<(String, String)> = Vec::new();
    let mut current_bad = false;
    let mut entry_index = 0usize;
    let mut i = 0usize;
    while i < lines.len() {
        let line = lines[i].trim().to_owned();
        i += 1;
        if line.is_empty() {
            continue;
        }
        if let Some(header) = line.strip_prefix("[[") {
            if let Some(inner) = header.strip_suffix("]]") {
                if where_ == Where::Entry {
                    entry_decision(&current, current_bad, entry_index, &mut out);
                    entry_index += 1;
                    current = Vec::new();
                    current_bad = false;
                }
                where_ = match normalize_table_header(inner).as_deref() {
                    Some("skills.config") => Where::Entry,
                    Some(_) => Where::Other,
                    None => {
                        out.block_all = true;
                        out.reasons.push(
                            "codex config has a malformed table header; all skills blocked"
                                .to_owned(),
                        );
                        return out;
                    }
                };
            } else {
                out.block_all = true;
                out.reasons.push(
                    "codex config has a malformed table header; all skills blocked".to_owned(),
                );
                return out;
            }
            continue;
        }
        if line.starts_with('[') {
            if let Some(inner) = line.strip_prefix('[').and_then(|s| s.strip_suffix(']')) {
                if where_ == Where::Entry {
                    entry_decision(&current, current_bad, entry_index, &mut out);
                    entry_index += 1;
                    current = Vec::new();
                    current_bad = false;
                }
                match normalize_table_header(inner).as_deref() {
                    Some("skills") => {
                        where_ = Where::Skills;
                    }
                    Some("skills.config") => {
                        // A single [skills.config] table (not the array
                        // form) cannot be read by the narrow parser:
                        // its settings could concern any skill.
                        out.block_all = true;
                        out.reasons.push(
                            "codex config uses a single [skills.config] table that could not be read; all skills blocked"
                                .to_owned(),
                        );
                        return out;
                    }
                    Some(_) => {
                        where_ = Where::Other;
                    }
                    None => {
                        out.block_all = true;
                        out.reasons.push(
                            "codex config has a malformed table header; all skills blocked"
                                .to_owned(),
                        );
                        return out;
                    }
                }
            } else {
                out.block_all = true;
                out.reasons.push(
                    "codex config has a malformed table header; all skills blocked".to_owned(),
                );
                return out;
            }
            continue;
        }
        match where_ {
            Where::Other => {}
            Where::Skills => {
                if let Some((key, value)) = line.split_once('=')
                    && key.trim().trim_matches('"').trim_matches('\'') == "config"
                {
                    let mut text_value = value.trim().to_owned();
                    if text_value.starts_with('[') {
                        let mut depth = bracket_delta(&text_value);
                        while depth > 0 && i < lines.len() {
                            // Track depth incrementally per appended
                            // line: rescanning the whole accumulated
                            // text each line is quadratic.
                            depth += bracket_delta(&lines[i]);
                            text_value.push('\n');
                            text_value.push_str(&lines[i]);
                            i += 1;
                        }
                        if depth > 0 {
                            out.block_all = true;
                            out.reasons.push(
                                    "codex inline skills.config could not be read (unterminated array); all skills blocked"
                                        .to_owned(),
                                );
                            return out;
                        }
                        if let Ok(inline_entries) = parse_inline_codex_array(&text_value) {
                            for entry in &inline_entries {
                                entry_decision(entry, false, entry_index, &mut out);
                                entry_index += 1;
                            }
                        } else {
                            out.block_all = true;
                            out.reasons.push(
                                "codex inline skills.config could not be read; all skills blocked"
                                    .to_owned(),
                            );
                            return out;
                        }
                    } else {
                        out.block_all = true;
                        out.reasons.push(
                            "codex inline skills.config form could not be read; all skills blocked"
                                .to_owned(),
                        );
                        return out;
                    }
                }
            }
            Where::Entry => {
                let Some((key, value)) = line.split_once('=') else {
                    current_bad = true;
                    continue;
                };
                let key = key.trim().trim_matches('"').trim_matches('\'').to_owned();
                if current.iter().any(|(k, _)| *k == key) {
                    current_bad = true;
                    continue;
                }
                current.push((key, value.trim().to_owned()));
            }
        }
        if entry_index > MAX_CODEX_ENTRIES {
            out.block_all = true;
            out.reasons.push(
                "codex config has too many skills.config entries; all skills blocked".to_owned(),
            );
            return out;
        }
    }
    if where_ == Where::Entry {
        entry_decision(&current, current_bad, entry_index, &mut out);
    }
    out
}

/// Replaces multiline basic/literal strings with empty single-line
/// placeholders (keeping newlines, so line structure survives), so the
/// line-based TOML reader cannot be fooled by a header-looking line
/// inside a string value elsewhere in the file.
fn clean_multiline_strings(text: &str) -> String {
    let chars: Vec<char> = text.chars().collect();
    let mut out: Vec<char> = Vec::with_capacity(chars.len());
    let mut i = 0usize;
    while i < chars.len() {
        let c = chars[i];
        let triple = if c == '"' && chars.get(i + 1) == Some(&'"') && chars.get(i + 2) == Some(&'"')
        {
            Some('"')
        } else if c == '\'' && chars.get(i + 1) == Some(&'\'') && chars.get(i + 2) == Some(&'\'') {
            Some('\'')
        } else {
            None
        };
        if let Some(quote) = triple {
            out.push(quote);
            out.push(quote);
            i += 3;
            while i < chars.len() {
                if chars[i] == '\n' {
                    out.push('\n');
                }
                if chars[i] == quote
                    && chars.get(i + 1) == Some(&quote)
                    && chars.get(i + 2) == Some(&quote)
                {
                    i += 3;
                    break;
                }
                i += 1;
            }
            continue;
        }
        if c == '"' || c == '\'' {
            // Copy a single-line string verbatim.
            let quote = c;
            out.push(c);
            i += 1;
            while i < chars.len() {
                out.push(chars[i]);
                let ch = chars[i];
                i += 1;
                if quote == '"' && ch == '\\' {
                    if i < chars.len() {
                        out.push(chars[i]);
                        i += 1;
                    }
                    continue;
                }
                if ch == quote || ch == '\n' {
                    break;
                }
            }
            continue;
        }
        out.push(c);
        i += 1;
    }
    out.iter().collect()
}

fn strip_toml_comment(line: &str) -> &str {
    let bytes = line.as_bytes();
    let mut quote: Option<u8> = None;
    let mut i = 0usize;
    while i < bytes.len() {
        let b = bytes[i];
        if let Some(q) = quote {
            if q == b'"' && b == b'\\' {
                i += 2;
                continue;
            }
            if b == q {
                quote = None;
            }
        } else if b == b'"' || b == b'\'' {
            quote = Some(b);
        } else if b == b'#' {
            return line[..i].trim_end();
        }
        i += 1;
    }
    line
}

/// Scans one single-line TOML string starting at `start` in `chars`.
/// Returns the decoded value and the position just past the closing
/// quote.
fn scan_toml_string(chars: &[char], start: usize) -> Option<(String, usize)> {
    let quote = *chars.get(start)?;
    if quote != '"' && quote != '\'' {
        return None;
    }
    let mut out: Vec<char> = Vec::new();
    let mut i = start + 1;
    while i < chars.len() {
        let c = chars[i];
        if quote == '"' && c == '\\' {
            let e = *chars.get(i + 1)?;
            match e {
                '"' => out.push('"'),
                '\\' => out.push('\\'),
                'n' => out.push('\n'),
                'r' => out.push('\r'),
                't' => out.push('\t'),
                'b' => out.push('\u{8}'),
                'f' => out.push('\u{c}'),
                'e' => out.push('\u{1b}'),
                'u' | 'U' => {
                    let width = if e == 'u' { 4 } else { 8 };
                    let digits: String = chars
                        .get(i + 2..i + 2 + width)
                        .map(|s| s.iter().collect())?;
                    let code = u32::from_str_radix(&digits, 16).ok()?;
                    out.push(char::from_u32(code)?);
                    i += 2 + width;
                    continue;
                }
                _ => return None,
            }
            i += 2;
            continue;
        }
        if c == quote {
            return Some((out.iter().collect(), i + 1));
        }
        out.push(c);
        i += 1;
    }
    None
}

/// Parses one single-line TOML string token (basic `"..."` with escapes,
/// or literal `'...'`). The whole token must be exactly the string.
fn parse_toml_string(token: &str) -> Result<String, ()> {
    let token = token.trim();
    let chars: Vec<char> = token.chars().collect();
    let (value, next) = scan_toml_string(&chars, 0).ok_or(())?;
    if next != chars.len() {
        return Err(());
    }
    Ok(value)
}

/// Codex `agents/openai.yaml` posture for one skill.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OpenaiState {
    Allowed,
    ExplicitOnly,
    Unread,
}

/// The stamp comparison helper for one skill's `openai.yaml`: the file's
/// own (link-level) fingerprint when it exists as a file or a link, so a
/// replacement is noticed even though a link itself is never read.
#[must_use]
pub fn openai_stamp(skill_dir: &Path) -> Option<FileStamp> {
    let path = skill_dir.join("agents").join("openai.yaml");
    let metadata = std::fs::symlink_metadata(&path).ok()?;
    if metadata.file_type().is_symlink() || metadata.is_file() {
        Some(stamp_from(&metadata))
    } else {
        None
    }
}

/// Whether Codex offers this skill to the model, from
/// `agents/openai.yaml`, mirroring `codex_implicit_invocation` in
/// `sneck/native_state.py`: a symlinked `agents` folder, a symlinked
/// or unreadable file, or an unrecognized value all count as unread
/// (the skill is skipped).
#[must_use]
pub fn openai_yaml_state(skill_dir: &Path, deadline: Option<Deadline>) -> OpenaiState {
    let folder = skill_dir.join("agents");
    if std::fs::symlink_metadata(&folder).is_ok_and(|m| m.file_type().is_symlink()) {
        return OpenaiState::Unread;
    }
    let path = folder.join("openai.yaml");
    match std::fs::symlink_metadata(&path) {
        Err(_) => return OpenaiState::Allowed,
        Ok(meta) if meta.file_type().is_symlink() || !meta.is_file() => {
            return OpenaiState::Unread;
        }
        Ok(_) => {}
    }
    let Some(bytes) = read_regular_capped(&path, MAX_CODEX_METADATA_BYTES, deadline) else {
        return OpenaiState::Unread;
    };
    let Ok(text) = std::str::from_utf8(&bytes) else {
        return OpenaiState::Unread;
    };
    let raw = match policy_value(text) {
        PolicyRead::Absent => return OpenaiState::Allowed,
        PolicyRead::Unreadable => return OpenaiState::Unread,
        PolicyRead::Value(raw) => raw,
    };
    match raw.as_str() {
        "true" | "True" | "TRUE" => OpenaiState::Allowed,
        "false" | "False" | "FALSE" => OpenaiState::ExplicitOnly,
        _ => OpenaiState::Unread,
    }
}

fn strip_yaml_comment(line: &str) -> &str {
    let bytes = line.as_bytes();
    for (i, &b) in bytes.iter().enumerate() {
        if b == b'#' && (i == 0 || matches!(bytes[i - 1], b' ' | b'\t')) {
            return line[..i].trim_end();
        }
    }
    line.trim_end()
}

/// What a `policy:` mapping in `agents/openai.yaml` resolved to.
enum PolicyRead {
    /// No policy mapping, or a mapping without the key: no restriction.
    Absent,
    /// The raw `allow_implicit_invocation` value text.
    Value(String),
    /// A policy mapping is present but could not be read fully:
    /// fail closed (the skill is skipped).
    Unreadable,
}

fn flow_policy_value(rest: &str) -> PolicyRead {
    // A scalar `policy:` value is not a mapping (the Python reference
    // also reads it as no policy value); a `{...}` value that does not
    // parse fully is unreadable rather than silently allowed.
    if !rest.starts_with('{') {
        return PolicyRead::Absent;
    }
    let Some(inner) = rest.strip_prefix('{').and_then(|s| s.strip_suffix('}')) else {
        return PolicyRead::Unreadable;
    };
    let mut seen_keys: Vec<String> = Vec::new();
    let mut found: Option<String> = None;
    for item in inner.split(',') {
        let item = item.trim();
        if item.is_empty() {
            continue;
        }
        let Some((key, value)) = item.split_once(':') else {
            return PolicyRead::Unreadable;
        };
        let key = key.trim().trim_matches(|c| c == '"' || c == '\'');
        if seen_keys.iter().any(|k| k == key) {
            return PolicyRead::Unreadable;
        }
        seen_keys.push(key.to_owned());
        if key == "allow_implicit_invocation" {
            found = Some(value.trim().to_owned());
        }
    }
    match found {
        Some(value) => PolicyRead::Value(value),
        None => PolicyRead::Absent,
    }
}

fn block_policy_value(lines: &[String]) -> PolicyRead {
    let mut child_indent: Option<usize> = None;
    let mut seen_keys: Vec<String> = Vec::new();
    let mut found: Option<String> = None;
    for line in lines {
        if line.trim().is_empty() {
            continue;
        }
        let indent = line.len() - line.trim_start_matches(' ').len();
        if line[indent..].starts_with('\t') {
            return PolicyRead::Unreadable;
        }
        if indent == 0 {
            return match found {
                Some(value) => PolicyRead::Value(value),
                None => PolicyRead::Absent,
            };
        }
        if child_indent.is_none() {
            child_indent = Some(indent);
        }
        if Some(indent) == child_indent {
            let content = &line[indent..];
            // A sequence entry or a colon-less line at the child
            // level is not a plain readable mapping.
            if content.starts_with('-') {
                return PolicyRead::Unreadable;
            }
            let Some(sep) = line.find(':') else {
                return PolicyRead::Unreadable;
            };
            let key = line[..sep].trim().trim_matches(|c| c == '"' || c == '\'');
            if seen_keys.iter().any(|k| k == key) {
                return PolicyRead::Unreadable;
            }
            seen_keys.push(key.to_owned());
            if key == "allow_implicit_invocation" {
                found = Some(line[sep + 1..].trim().to_owned());
            }
        }
    }
    match found {
        Some(value) => PolicyRead::Value(value),
        None => PolicyRead::Absent,
    }
}

fn policy_value(text: &str) -> PolicyRead {
    let lines: Vec<String> = text
        .split('\n')
        .map(|l| strip_yaml_comment(l).to_owned())
        .collect();
    let mut found_policy = false;
    for (index, line) in lines.iter().enumerate() {
        let Some(sep) = line.find(':') else {
            continue;
        };
        let key = line[..sep].trim().trim_matches(|c| c == '"' || c == '\'');
        if key != "policy" || line.starts_with(' ') || line.starts_with('\t') {
            continue;
        }
        if found_policy {
            // A second top-level `policy:` key: the mapping as a whole
            // cannot be read unambiguously.
            return PolicyRead::Unreadable;
        }
        found_policy = true;
        let rest = line[sep + 1..].trim();
        let read = if rest.is_empty() {
            block_policy_value(&lines[index + 1..])
        } else {
            flow_policy_value(rest)
        };
        match read {
            PolicyRead::Absent => {}
            other => return other,
        }
    }
    PolicyRead::Absent
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::sync::atomic::{AtomicU64, Ordering};

    static COUNTER: AtomicU64 = AtomicU64::new(0);

    /// A path for a double-quoted TOML string, where `\` starts an escape.
    fn toml_text(path: &Path) -> String {
        path.to_string_lossy().replace('\\', "\\\\")
    }

    fn temp_dir(tag: &str) -> PathBuf {
        let n = COUNTER.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!(
            "sneck-pick-settings-test-{}-{tag}-{n}",
            std::process::id()
        ));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("temp dir");
        dir
    }

    fn write_file(path: &Path, text: &str) {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent).expect("parent");
        }
        let mut file = std::fs::File::create(path).expect("create");
        file.write_all(text.as_bytes()).expect("write");
    }

    fn skill_doc(base: &Path, name: &str) -> PathBuf {
        let dir = base.join("skills").join(name);
        std::fs::create_dir_all(&dir).expect("skill dir");
        dir.join("SKILL.md")
    }

    #[test]
    fn unreadable_managed_dropin_dir_fails_closed() {
        // Item 13: a managed-settings.d that exists but cannot be
        // read must block all skills, not count as empty.
        let base = temp_dir("dropinunreadable");
        let managed_dir = base.join("sys");
        std::fs::create_dir_all(&managed_dir).expect("sys dir");
        let managed = managed_dir.join("managed-settings.json");
        write_file(&managed, "{}");
        let env = |_: &str| None;
        // Absent drop-in dir: fine, flag false, only the managed file.
        let (files, _managed_files, unreadable) =
            candidate_files_with_managed("claude-code", &env, Some(managed.clone()));
        assert!(!unreadable);
        assert_eq!(
            files.last().map(std::path::PathBuf::as_path),
            Some(managed.as_path())
        );
        // Drop-in "directory" is a regular file: unreadable as a dir.
        write_file(&managed_dir.join("managed-settings.d"), "not a dir");
        let (files2, _managed_files2, unreadable2) =
            candidate_files_with_managed("claude-code", &env, Some(managed.clone()));
        assert!(unreadable2);
        let eff = load_effective_for_files_with_dropin_state(
            "claude-code",
            &files2,
            &[],
            unreadable2,
            None,
        );
        assert!(eff.block_all);
        assert!(
            eff.blocked_reasons
                .iter()
                .any(|r| r.contains("managed-settings.d")),
            "reasons: {:?}",
            eff.blocked_reasons
        );
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn strict_plugin_only_customization_from_managed() {
        // Item 17: managed strictPluginOnlyCustomization locks
        // customization to plugins. true or ["skills"] blocks user/
        // project skills; ["hooks"] is only reported; anything
        // unexpected fails closed; user files have no effect.
        let base = temp_dir("strictplugin");
        let managed = base.join("managed-settings.json");
        let load = |text: &str| {
            write_file(&managed, text);
            load_effective_for_files_managed(
                "claude-code",
                std::slice::from_ref(&managed),
                Some(&managed),
                None,
            )
        };
        let eff = load(r#"{"strictPluginOnlyCustomization":true}"#);
        assert!(eff.block_all);
        assert!(
            eff.blocked_reasons
                .iter()
                .any(|r| r.contains("strictPluginOnlyCustomization")),
            "{:?}",
            eff.blocked_reasons
        );
        let eff = load(r#"{"strictPluginOnlyCustomization":["skills"]}"#);
        assert!(eff.block_all);
        // Official surface names (settings-reference): skills,
        // agents, hooks, mcp. "mcp" alone permits personal skills;
        // "mcpServers" is not a surface name and fails closed here.
        let eff = load(r#"{"strictPluginOnlyCustomization":["mcp"]}"#);
        assert!(!eff.block_all);
        assert_eq!(eff.blocked_reasons, [] as [std::string::String; 0]);
        let eff = load(r#"{"strictPluginOnlyCustomization":["skills","mcp"]}"#);
        assert!(eff.block_all);
        let eff = load(r#"{"strictPluginOnlyCustomization":["mcpServers"]}"#);
        assert!(eff.block_all, "unknown surface name must fail closed");
        let eff = load(r#"{"strictPluginOnlyCustomization":["agents","hooks"]}"#);
        assert!(!eff.block_all);
        assert!(
            eff.blocked_reasons
                .iter()
                .any(|r| r.contains("strictPluginOnlyCustomization")),
            "{:?}",
            eff.blocked_reasons
        );
        let eff = load(r#"{"strictPluginOnlyCustomization":false}"#);
        assert!(!eff.block_all);
        assert_eq!(eff.blocked_reasons, [] as [std::string::String; 0]);
        let eff = load(r#"{"strictPluginOnlyCustomization":"true"}"#);
        assert!(eff.block_all, "unexpected string value must fail closed");
        let eff =
            load(r#"{"strictPluginOnlyCustomization":true,"strictPluginOnlyCustomization":false}"#);
        assert!(eff.block_all, "duplicate key must fail closed");
        // Same key in a user (non-managed) file: no effect.
        write_file(&managed, r#"{"strictPluginOnlyCustomization":true}"#);
        let eff = load_effective_for_files_managed(
            "claude-code",
            std::slice::from_ref(&managed),
            None,
            None,
        );
        assert!(!eff.block_all);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn strict_plugin_only_final_value_wins() {
        // Item 3 repro: later managed files replace single values,
        // so true in the managed file then false in a drop-in must
        // NOT stay blocked; the effective value is decided once.
        let base = temp_dir("strictorder");
        let managed = base.join("managed-settings.json");
        let dropin = base.join("managed-settings.d").join("10-false.json");
        let load2 = |first: &str, second: &str| {
            write_file(&managed, first);
            write_file(&dropin, second);
            let files = vec![managed.clone(), dropin.clone()];
            let managed_files = files.clone();
            load_effective_for_files_with_dropin_state(
                "claude-code",
                &files,
                &managed_files,
                false,
                None,
            )
        };
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":true}"#,
            r#"{"strictPluginOnlyCustomization":false}"#,
        );
        assert!(!eff.block_all, "true then false must not stay blocked");
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":["skills"]}"#,
            r#"{"strictPluginOnlyCustomization":false}"#,
        );
        assert!(!eff.block_all, "[skills] then false must not stay blocked");
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":false}"#,
            r#"{"strictPluginOnlyCustomization":true}"#,
        );
        assert!(eff.block_all, "false then true must block");
        // An unreadable intermediate value overridden by a valid
        // final one does not fail closed; an unreadable final does.
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":"true"}"#,
            r#"{"strictPluginOnlyCustomization":false}"#,
        );
        assert!(!eff.block_all, "invalid then valid false must not block");
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":false}"#,
            r#"{"strictPluginOnlyCustomization":"true"}"#,
        );
        assert!(eff.block_all, "valid then invalid must fail closed");
        // Array + array unions (Claude docs: lists combine):
        // ["skills"] then ["hooks"] still blocks skills.
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":["skills"]}"#,
            r#"{"strictPluginOnlyCustomization":["hooks"]}"#,
        );
        assert!(eff.block_all, "array union must keep skills locked");
        // ["hooks"] then ["agents"]: hooks noted, skills not blocked.
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":["hooks"]}"#,
            r#"{"strictPluginOnlyCustomization":["agents"]}"#,
        );
        assert!(!eff.block_all);
        assert!(
            eff.blocked_reasons
                .iter()
                .any(|r| r.contains("strictPluginOnlyCustomization")),
            "{:?}",
            eff.blocked_reasons
        );
        // Scalar true then array: the later value replaces (type change).
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":true}"#,
            r#"{"strictPluginOnlyCustomization":["hooks"]}"#,
        );
        assert!(!eff.block_all, "later array replaces earlier scalar true");
        // Invalid then valid array: the valid array wins.
        let eff = load2(
            r#"{"strictPluginOnlyCustomization":"true"}"#,
            r#"{"strictPluginOnlyCustomization":["hooks"]}"#,
        );
        assert!(!eff.block_all, "invalid then valid array must not block");
        assert!(
            eff.blocked_reasons
                .iter()
                .any(|r| r.contains("strictPluginOnlyCustomization")),
            "{:?}",
            eff.blocked_reasons
        );
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn claude_overrides_and_deny() {
        let base = temp_dir("claude");
        let user = base.join("settings.json");
        write_file(
            &user,
            r#"{"skillOverrides":{"off-skill":"off","user-skill":"user-invocable-only","on-skill":"on","name-skill":"name-only"},"permissions":{"deny":["Skill(denied-skill)","Bash(rm *)"]}}"#,
        );
        let eff = load_effective_for_files("claude-code", &[user], None);
        assert!(!eff.block_all);
        let doc = skill_doc(&base, "x");
        let dir = doc.parent().expect("dir").to_path_buf();
        for (name, allowed) in [
            ("off-skill", false),
            ("user-skill", false),
            ("on-skill", true),
            ("name-skill", true),
            ("denied-skill", false),
            ("other", true),
        ] {
            assert_eq!(
                eff.allows_skill("claude-code", name, &doc, &dir, None),
                allowed,
                "{name}"
            );
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn claude_skill_deny_specifier_forms() {
        // Documented forms (code.claude.com/docs/en/permissions and
        // /skills#restrict-claude-code-skill-access): exact, glob,
        // name-with-any-arguments, and the skill: alias form.
        assert!(skill_deny_matches("pdf-tools", "pdf-tools", "pdf-tools"));
        assert!(!skill_deny_matches("pdf-tools", "csv-clean", "csv-clean"));
        assert!(skill_deny_matches("pdf-*", "pdf-tools", "pdf-tools"));
        assert!(!skill_deny_matches("pdf-*", "csv-clean", "csv-clean"));
        assert!(skill_deny_matches("*", "anything", "anything"));
        assert!(skill_deny_matches("pdf-tools *", "pdf-tools", "pdf-tools"));
        assert!(!skill_deny_matches("pdf-tools *", "pdf-other", "pdf-other"));
        assert!(skill_deny_matches("skill:deploy", "deploy", "folder-a"));
        assert!(skill_deny_matches("skill:deploy", "other-name", "deploy"));
        assert!(!skill_deny_matches("skill:deploy", "other", "folder-a"));
        assert!(glob_match("a*c*e", "abcde"));
        assert!(!glob_match("a*c*e", "abcdf"));
        assert!(glob_match("", ""));
        assert!(!glob_match("", "x"));
    }

    #[test]
    fn claude_managed_overrides_user_and_bare_deny_blocks_all() {
        let base = temp_dir("managed");
        let user = base.join("user.json");
        let managed = base.join("managed.json");
        write_file(&user, r#"{"skillOverrides":{"a":"on"}}"#);
        write_file(&managed, r#"{"skillOverrides":{"a":"off"}}"#);
        let eff = load_effective_for_files("claude-code", &[user.clone(), managed], None);
        assert!(eff.claude_off.contains("a"));
        write_file(&user, r#"{"permissions":{"deny":["Skill"]}}"#);
        let eff = load_effective_for_files("claude-code", &[user], None);
        assert!(eff.deny_all);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn claude_unparsable_settings_block_all() {
        let base = temp_dir("badclaude");
        let doc = skill_doc(&base, "x");
        let dir = doc.parent().expect("dir").to_path_buf();
        for text in [
            "{not json",
            r#"{"a":1,"a":2}"#,
            r#"{"skillOverrides":{"a":"sideways"}}"#,
            r#"{"skillOverrides":[]}"#,
            r#"{"permissions":{"deny":"Skill(a)"}}"#,
            r#"{"permissions":{"deny":["Skill("]}}"#,
            r#"["top","level"]"#,
        ] {
            let file = base.join("settings.json");
            write_file(&file, text);
            let eff = load_effective_for_files("claude-code", &[file], None);
            assert!(eff.block_all, "text={text}");
            assert!(!eff.allows_skill("claude-code", "anything", &doc, &dir, None));
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn codex_rules_last_match_wins() {
        let base = temp_dir("codexrules");
        let doc = skill_doc(&base, "pdf-tools");
        let dir = doc.parent().expect("dir").to_path_buf();
        let cfg = base.join("config.toml");
        write_file(
            &cfg,
            &format!(
                "model = \"gpt-x\"\n\n[profiles.personal]\nname = \"ignored\"\n\n[[skills.config]]\nname = \"pdf-tools\"\nenabled = false\n\n[[skills.config]]\npath = \"{}\"\nenabled = true\n",
                toml_text(&doc)
            ),
        );
        let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
        assert!(!eff.block_all, "rules={:?}", eff.codex_decisions);
        assert!(eff.allows_skill("codex", "pdf-tools", &doc, &dir, None));
        write_file(
            &cfg,
            "[[skills.config]]\nname = \"pdf-tools\"\nenabled = false\n",
        );
        let eff = load_effective_for_files("codex", &[cfg], None);
        assert!(!eff.allows_skill("codex", "pdf-tools", &doc, &dir, None));
        assert!(eff.allows_skill("codex", "other", &doc, &dir, None));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn codex_bad_entries_block_only_concerned_skills() {
        let base = temp_dir("badcodex");
        let doc = skill_doc(&base, "x");
        let dir = doc.parent().expect("dir").to_path_buf();
        // Missing/non-boolean enabled with a readable name selector:
        // only that skill is blocked, with a recorded reason.
        for text in [
            "[[skills.config]]\nname = \"x\"\n",
            "[[skills.config]]\nname = \"x\"\nenabled = \"false\"\n",
            "[[skills.config]]\nname = \"x\"\nname = \"y\"\nenabled = true\n",
        ] {
            let cfg = base.join("config.toml");
            write_file(&cfg, text);
            let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
            assert!(!eff.block_all, "text={text}");
            assert!(!eff.blocked_reasons.is_empty(), "text={text}");
            assert!(
                !eff.allows_skill("codex", "x", &doc, &dir, None),
                "text={text}"
            );
            assert!(
                eff.allows_skill("codex", "other", &doc, &dir, None),
                "text={text}"
            );
        }
        // Both selectors present: both concerned skills are blocked.
        let cfg = base.join("config.toml");
        write_file(
            &cfg,
            "[[skills.config]]\nname = \"x\"\npath = \"/x/SKILL.md\"\nenabled = true\n",
        );
        let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
        assert!(!eff.block_all);
        assert!(!eff.allows_skill("codex", "x", &doc, &dir, None));
        assert!(eff.allows_skill("codex", "other", &doc, &dir, None));
        // A later readable enable for the same path wins over the block.
        write_file(
            &cfg,
            &format!(
                "[[skills.config]]\npath = \"{}\"\n\n[[skills.config]]\npath = \"{}\"\nenabled = true\n",
                toml_text(&doc),
                toml_text(&doc)
            ),
        );
        let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
        assert!(!eff.block_all);
        assert!(eff.allows_skill("codex", "x", &doc, &dir, None));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn codex_unreadable_affected_path_blocks_all_with_reason() {
        let base = temp_dir("badcodexall");
        let doc = skill_doc(&base, "x");
        let dir = doc.parent().expect("dir").to_path_buf();
        for text in [
            "[[skills.config]]\nenabled = false\n",
            "[[skills.config]]\npath = \"relative/SKILL.md\"\nenabled = false\n",
            "[skills]\nconfig = [{name = }]\n",
            "[skills]\nconfig = \"nope\"\n",
        ] {
            let cfg = base.join("config.toml");
            write_file(&cfg, text);
            let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
            assert!(eff.block_all, "text={text}");
            assert!(!eff.blocked_reasons.is_empty(), "text={text}");
            assert!(
                !eff.allows_skill("codex", "x", &doc, &dir, None),
                "text={text}"
            );
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn codex_inline_config_form() {
        let base = temp_dir("inlinecodex");
        let doc = skill_doc(&base, "pdf-tools");
        let dir = doc.parent().expect("dir").to_path_buf();
        let cfg = base.join("config.toml");
        write_file(
            &cfg,
            &format!(
                "[skills]\nconfig = [\n  {{path = \"{}\", enabled = false}},\n  {{name = \"other\", enabled = true}},\n]\n",
                toml_text(&doc)
            ),
        );
        let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
        assert!(!eff.block_all, "reasons={:?}", eff.blocked_reasons);
        assert!(!eff.allows_skill("codex", "pdf-tools", &doc, &dir, None));
        assert!(eff.allows_skill("codex", "other", &doc, &dir, None));
        // An empty inline array is valid and blocks nothing.
        write_file(&cfg, "[skills]\nconfig = []\n");
        let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
        assert!(!eff.block_all);
        assert!(eff.allows_skill("codex", "pdf-tools", &doc, &dir, None));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn codex_header_spacing_and_quoting() {
        let base = temp_dir("headernorm");
        let doc = skill_doc(&base, "pdf-tools");
        let dir = doc.parent().expect("dir").to_path_buf();
        let cfg = base.join("config.toml");
        for header in [
            "[[ skills . config ]]",
            "[['skills'.config]]",
            "[[skills .config]]",
        ] {
            write_file(
                &cfg,
                &format!("{header}\nname = \"pdf-tools\"\nenabled = false\n"),
            );
            let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
            assert!(!eff.block_all, "header={header}");
            assert!(
                !eff.allows_skill("codex", "pdf-tools", &doc, &dir, None),
                "header={header}"
            );
            assert!(
                eff.allows_skill("codex", "other", &doc, &dir, None),
                "header={header}"
            );
        }
        // A single [skills.config] table is not the array form: the
        // narrow reader cannot read it, so it blocks fail-closed.
        write_file(
            &cfg,
            "[skills.config]\nname = \"pdf-tools\"\nenabled = false\n",
        );
        let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
        assert!(eff.block_all);
        assert_ne!(eff.blocked_reasons, [] as [std::string::String; 0]);
        // A malformed skills.* header blocks fail-closed too.
        write_file(&cfg, "[[skills.]]\nname = \"pdf-tools\"\nenabled = false\n");
        let eff = load_effective_for_files("codex", std::slice::from_ref(&cfg), None);
        assert!(eff.block_all);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn codex_multiline_string_elsewhere_does_not_fool_the_reader() {
        let base = temp_dir("multiline");
        let cfg = base.join("config.toml");
        write_file(
            &cfg,
            "note = \"\"\"\n[[skills.config]]\nname = \"pdf-tools\"\nenabled = false\n\"\"\"\n",
        );
        let eff = load_effective_for_files("codex", &[cfg], None);
        assert!(!eff.block_all);
        assert_eq!(eff.codex_decisions.len(), 0);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn openai_yaml_states() {
        let base = temp_dir("openai");
        let root = base.join("skills").join("s1");
        std::fs::create_dir_all(root.join("agents")).expect("agents");
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Allowed);
        write_file(
            &root.join("agents/openai.yaml"),
            "policy:\n  allow_implicit_invocation: false\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::ExplicitOnly);
        write_file(
            &root.join("agents/openai.yaml"),
            "policy: {allow_implicit_invocation: false}\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::ExplicitOnly);
        write_file(
            &root.join("agents/openai.yaml"),
            "policy:\n  allow_implicit_invocation: true\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Allowed);
        write_file(
            &root.join("agents/openai.yaml"),
            "policy:\n  allow_implicit_invocation: \"false\"\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        // A colon-less item inside a flow mapping: present but unreadable.
        write_file(
            &root.join("agents/openai.yaml"),
            "policy: {allow_implicit_invocation false}\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        // Quoted flow keys do match.
        write_file(
            &root.join("agents/openai.yaml"),
            "policy: {\"allow_implicit_invocation\": false}\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::ExplicitOnly);
        // Duplicate top-level policy keys are unreadable.
        write_file(
            &root.join("agents/openai.yaml"),
            "policy:\n  other: 1\npolicy:\n  allow_implicit_invocation: false\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        // Tab-indented block content is unreadable.
        write_file(
            &root.join("agents/openai.yaml"),
            "policy:\n\tallow_implicit_invocation: false\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        // A flow mapping without the key imposes no restriction.
        write_file(&root.join("agents/openai.yaml"), "policy: {other: 1}\n");
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Allowed);
        // Item 10: a quoted top-level "policy" key is still the policy
        // key (quoted keys must not fail open to Allowed).
        write_file(
            &root.join("agents/openai.yaml"),
            "\"policy\":\n  allow_implicit_invocation: false\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::ExplicitOnly);
        write_file(
            &root.join("agents/openai.yaml"),
            "'policy': {allow_implicit_invocation: false}\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::ExplicitOnly);
        // Duplicate allow_implicit_invocation (true then false) must
        // not fail open on the first value.
        write_file(
            &root.join("agents/openai.yaml"),
            "policy:\n  allow_implicit_invocation: true\n  allow_implicit_invocation: false\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        write_file(
            &root.join("agents/openai.yaml"),
            "policy: {allow_implicit_invocation: true, allow_implicit_invocation: false}\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        // A block sequence under policy is not a plain mapping.
        write_file(
            &root.join("agents/openai.yaml"),
            "policy:\n  - allow_implicit_invocation: false\n",
        );
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn openai_yaml_symlinks_are_unread() {
        let base = temp_dir("openailink");
        let root = base.join("skills").join("s1");
        std::fs::create_dir_all(root.join("agents")).expect("agents");
        let target = base.join("real.yaml");
        write_file(&target, "policy:\n  allow_implicit_invocation: true\n");
        std::os::unix::fs::symlink(&target, root.join("agents/openai.yaml")).expect("link");
        assert_eq!(openai_yaml_state(&root, None), OpenaiState::Unread);
        let _ = std::fs::remove_dir_all(&base);
    }
}
