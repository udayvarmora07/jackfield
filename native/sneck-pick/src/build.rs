//! Building and maintaining the single-file index (`index/AGENT.bin`)
//! per the design in `../FORMAT.md` §6: enumerate by stat only, reuse
//! stamp-clean entries without re-reading, hash-check racy entries,
//! rebuild only dirty skills within the soft budget, and save a valid
//! partial file so the next prompt resumes. Agent policy is never
//! cached here: the index holds content only, and `settings` is
//! applied fresh at rank time by the caller.

use std::collections::HashSet;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::Deadline;
use crate::frontmatter;
use crate::index::{
    FileStamp, Hash64, IndexFile, KIND_DISABLED, KIND_ENABLED, KIND_MIRROR, KIND_SKIPPED,
    MAX_ENTRIES, MAX_PAYLOAD, NewEntry, build_file, build_file_and_index, stamp_from, stamp_of,
    valid_skill_name,
};
use crate::roots;
use crate::settings;

/// Per-agent catalogue cap (maintainer-approved): at most this
/// many distinct candidate personal skill folders (with a
/// recognized document, enabled or disabled) are ever ranked or
/// published. The 5,001st candidate stops enumeration; nothing
/// truncated is built or saved, and the hook stays silent.
pub const SKILL_LIMIT: usize = 5000;

/// Largest skill file read into memory for building one entry.
pub const MAX_SKILL_BYTES: usize = 1024 * 1024;
/// Largest skill file streamed for content hashing (design cap).
const MAX_HASH_BYTES: u64 = 16 * 1024 * 1024;

/// One enumerated skill folder with its current stamps (stat only).
#[derive(Debug, Clone)]
pub struct EnumeratedSkill {
    /// Index of the root (in the caller's folder list) this skill
    /// came from; earlier roots win name claims and dedupe ties.
    pub root_index: usize,
    pub dir_name: String,
    pub dir_path: PathBuf,
    pub doc_path: PathBuf,
    /// Stamp of `SKILL.md` (any file type), or `None` when absent.
    pub doc_stamp: Option<FileStamp>,
    /// Whether `SKILL.md` stat'ed as a regular file (safe to read).
    pub doc_is_file: bool,
    /// Stamp of `SKILL.md.disabled`, or `None` when absent.
    pub disabled_stamp: Option<FileStamp>,
    /// Stamp of `agents/openai.yaml` (Codex), `FileStamp::ZERO` when
    /// absent or not applicable.
    pub aux_stamp: FileStamp,
}

fn meta_stamp(path: &Path) -> (Option<FileStamp>, bool) {
    match std::fs::metadata(path) {
        Ok(m) => (Some(stamp_from(&m)), m.is_file()),
        Err(_) => (None, false),
    }
}

/// Enumerates skill folders from `folders` (roots in order). A folder
/// name is claimed only once the folder yields a document
/// (`SKILL.md` or `SKILL.md.disabled`), so an empty folder or a plain
/// file in an earlier root cannot hide a real skill in a later root.
/// Output is sorted by (root order, folder name), stat-ing each
/// document.
/// Returns `(skills, complete, over_limit)`: `over_limit` is set
/// when a `(SKILL_LIMIT + 1)`th candidate folder was found (the
/// list then holds exactly `SKILL_LIMIT + 1` entries and enumeration
/// stops — a truncated catalogue is never built or published).
/// Returns `None` only when the deadline passes before enumeration
/// starts or the raw entry cap is exceeded; a deadline
/// mid-enumeration returns the partial list with `complete = false`.
#[must_use]
pub fn enumerate(
    folders: &[PathBuf],
    agent: &str,
    deadline: Option<Deadline>,
) -> Option<(Vec<EnumeratedSkill>, bool, bool)> {
    if deadline.is_some_and(|d| d.expired()) {
        return None;
    }
    // (root_index, dir_name, path, is_dir when the directory entry
    // knows it without a stat syscall; None = unknown, stat later)
    let mut collected: Vec<(usize, String, PathBuf, Option<bool>)> = Vec::new();
    for (root_index, folder) in folders.iter().enumerate() {
        let Ok(read_dir) = std::fs::read_dir(folder) else {
            continue;
        };
        for entry in read_dir.filter_map(Result::ok) {
            if deadline.is_some_and(|d| d.expired()) {
                return Some((Vec::new(), false, false));
            }
            let Some(name) = entry.file_name().to_str().map(str::to_owned) else {
                continue;
            };
            if collected.len() >= MAX_ENTRIES {
                return None;
            }
            // Symlinks and unknown types stay None: is_dir() below
            // follows links, so a symlinked skill folder still counts.
            let known_is_dir = entry.file_type().ok().and_then(|ft| {
                if ft.is_dir() {
                    Some(true)
                } else if ft.is_file() {
                    Some(false)
                } else {
                    None
                }
            });
            collected.push((root_index, name, entry.path(), known_is_dir));
        }
    }
    collected.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
    // Claims are root-qualified: the same folder name in two roots
    // (e.g. `.agents/skills/x` and `.codex/skills/x`) is two folders
    // and both survive enumeration (item 4); the duplicate-identity
    // rule in the builder decides what that means for suggestions.
    let mut claimed: HashSet<(usize, String)> = HashSet::new();
    let mut complete = true;
    let mut over_limit = false;
    let mut out: Vec<EnumeratedSkill> = Vec::with_capacity(collected.len());
    for (root_index, name, dir_path, known_is_dir) in collected {
        if deadline.is_some_and(|d| d.expired()) {
            complete = false;
            break;
        }
        // file_type from readdir avoids a stat per folder on most
        // filesystems; symlinks/unknown fall back to is_dir().
        let is_dir = known_is_dir.unwrap_or_else(|| dir_path.is_dir());
        if !is_dir {
            continue;
        }
        let doc_path = dir_path.join("SKILL.md");
        let (doc_stamp, doc_is_file) = meta_stamp(&doc_path);
        // The disabled file only matters when SKILL.md is absent
        // (renaming SKILL.md to SKILL.md.disabled surfaces then);
        // statting it for every enabled skill would double the
        // per-prompt stat count for no decision difference.
        let disabled_stamp = if doc_stamp.is_none() {
            stamp_of(&dir_path.join("SKILL.md.disabled"))
        } else {
            None
        };
        // Claim the (root, folder name) only now that the folder
        // yielded a document (or a disabled document); earlier
        // roots' empty folders and plain files never claim.
        if doc_stamp.is_none() && disabled_stamp.is_none() {
            continue;
        }
        if !claimed.insert((root_index, name.clone())) {
            continue;
        }
        let aux_stamp = if agent == "codex" {
            settings::openai_stamp(&dir_path).unwrap_or(FileStamp::ZERO)
        } else {
            FileStamp::ZERO
        };
        let is_over = claimed.len() > SKILL_LIMIT;
        out.push(EnumeratedSkill {
            root_index,
            dir_name: name,
            dir_path,
            doc_path,
            doc_stamp,
            doc_is_file,
            disabled_stamp,
            aux_stamp,
        });
        if is_over {
            // 5,001st candidate: stop here with a bounded count.
            // Callers must not build, publish or rank this list.
            over_limit = true;
            complete = false;
            break;
        }
    }
    Some((out, complete, over_limit))
}

/// One enabled entry verified against the live filesystem this
/// prompt (stamp-clean, hash-checked, or freshly built+re-statted),
/// with the runtime paths policy and ranking need.
#[derive(Debug, Clone)]
pub struct VerifiedSkill {
    pub entry_index: usize,
    pub name: String,
    pub doc_path: PathBuf,
    pub dir_path: PathBuf,
}

/// The result of one build pass over an enumeration.
#[derive(Debug)]
pub struct BuildOutcome {
    pub index: IndexFile,
    /// The exact serialized bytes (shared with `index`, no copy).
    pub bytes: std::sync::Arc<Vec<u8>>,
    /// True when the scan was complete and every dirty skill was
    /// built (or hash-verified) this pass.
    pub complete: bool,
    pub verified: Vec<VerifiedSkill>,
}

struct OwnedEntry {
    name: String,
    dir_name: String,
    kind: u8,
    stamp: FileStamp,
    aux_stamp: FileStamp,
    content_hash: u64,
    payload: Vec<u8>,
    enum_index: usize,
    root_index: usize,
}

struct StreamedRead {
    hash: u64,
    /// Full file bytes when the file fits the collect cap.
    collected: Option<Vec<u8>>,
    total_len: u64,
    over_hash_cap: bool,
}

/// Why a streamed read stopped: the soft deadline expired (leave
/// the skill dirty for the next prompt) or a permanent IO error
/// (unreadable, vanished, not a regular file) that no later prompt
/// will fix on its own. Permanent failures become skipped entries
/// so one bad file cannot keep the index incomplete forever.
enum StreamFail {
    Deadline,
    Permanent,
}

/// Streams a file for content hashing: hashes at most
/// `MAX_HASH_BYTES` bytes, collects at most `collect_cap` bytes.
fn read_streaming(
    path: &Path,
    deadline: Option<Deadline>,
    collect_cap: usize,
) -> Result<StreamedRead, StreamFail> {
    let mut file = std::fs::File::open(path).map_err(|_| StreamFail::Permanent)?;
    let metadata = file.metadata().map_err(|_| StreamFail::Permanent)?;
    if !metadata.is_file() {
        return Err(StreamFail::Permanent);
    }
    let mut hasher = Hash64::new();
    let mut collected: Vec<u8> = Vec::new();
    let mut collecting = true;
    let mut total: u64 = 0;
    let mut chunk = vec![0u8; 65536];
    let mut over_hash_cap = false;
    loop {
        if deadline.is_some_and(|d| d.expired()) {
            return Err(StreamFail::Deadline);
        }
        let read = file.read(&mut chunk).map_err(|_| StreamFail::Permanent)?;
        if read == 0 {
            break;
        }
        let piece = &chunk[..read];
        let room = MAX_HASH_BYTES.saturating_sub(total);
        let room = usize::try_from(room).unwrap_or(usize::MAX);
        let feed = &piece[..room.min(piece.len())];
        hasher.update(feed);
        total += read as u64;
        if collecting {
            if total <= collect_cap as u64 {
                collected.extend_from_slice(piece);
            } else {
                collecting = false;
            }
        }
        if total > MAX_HASH_BYTES {
            over_hash_cap = true;
            break;
        }
    }
    Ok(StreamedRead {
        hash: hasher.finish(),
        collected: if collecting { Some(collected) } else { None },
        total_len: total,
        over_hash_cap,
    })
}

fn kind2_entry(
    name: String,
    enumerated: &EnumeratedSkill,
    stamp: FileStamp,
    content_hash: u64,
    enum_index: usize,
) -> OwnedEntry {
    OwnedEntry {
        name,
        dir_name: enumerated.dir_name.clone(),
        kind: KIND_SKIPPED,
        stamp,
        aux_stamp: enumerated.aux_stamp,
        content_hash,
        payload: Vec::new(),
        enum_index,
        root_index: enumerated.root_index,
    }
}

/// Builds one enabled entry from streamed bytes, or a kind-2 skipped
/// entry when the document cannot be built (oversized, unparseable,
/// unsafe identity, or policy-independent frontmatter gates). The
/// caller re-stats after this returns `Some`.
#[allow(clippy::too_many_lines)]
fn build_enabled_entry(
    enumerated: &EnumeratedSkill,
    agent: &str,
    model: &crate::semantic::Model<'_>,
    streamed: &StreamedRead,
    enum_index: usize,
) -> Option<OwnedEntry> {
    let stamp = enumerated.doc_stamp?;
    let name_for_skipped = |parsed_name: Option<&str>| -> String {
        match parsed_name {
            Some(raw) if !raw.trim().is_empty() => raw.to_owned(),
            _ => enumerated.dir_name.clone(),
        }
    };
    if streamed.total_len > MAX_SKILL_BYTES as u64 || streamed.over_hash_cap {
        return Some(kind2_entry(
            enumerated.dir_name.clone(),
            enumerated,
            stamp,
            streamed.hash,
            enum_index,
        ));
    }
    let bytes = streamed.collected.as_ref()?;
    let Ok(text) = std::str::from_utf8(bytes) else {
        return Some(kind2_entry(
            enumerated.dir_name.clone(),
            enumerated,
            stamp,
            streamed.hash,
            enum_index,
        ));
    };
    let Some(parsed) = frontmatter::parse_skill(text) else {
        return Some(kind2_entry(
            enumerated.dir_name.clone(),
            enumerated,
            stamp,
            streamed.hash,
            enum_index,
        ));
    };
    let identity = name_for_skipped(parsed.name.as_deref());
    // Skipped entries store under the (filesystem-safe) folder name,
    // never the raw frontmatter identity: an invalid identity such
    // as `../../evil` or a 300-char name must not reach build_file,
    // where it would make the whole index unbuildable.
    let skipped = |_| {
        kind2_entry(
            enumerated.dir_name.clone(),
            enumerated,
            stamp,
            streamed.hash,
            enum_index,
        )
    };
    if parsed.disable_model_invocation {
        return Some(skipped(identity));
    }
    let Some(description) = parsed.description.as_deref() else {
        return Some(skipped(identity));
    };
    if description.trim().is_empty() {
        return Some(skipped(identity));
    }
    if agent == "claude-code" && !valid_skill_name(&enumerated.dir_name) {
        return Some(skipped(identity));
    }
    if !valid_skill_name(&identity) {
        return Some(skipped(identity));
    }
    let entry = crate::semantic::build_skill(model, &identity, description, &parsed.body);
    match entry {
        Ok(entry) if entry.len() <= MAX_PAYLOAD => Some(OwnedEntry {
            name: identity,
            dir_name: enumerated.dir_name.clone(),
            kind: KIND_ENABLED,
            stamp,
            aux_stamp: enumerated.aux_stamp,
            content_hash: streamed.hash,
            payload: entry.as_bytes().to_vec(),
            enum_index,
            root_index: enumerated.root_index,
        }),
        _ => Some(skipped(identity)),
    }
}

/// True when `doc` is a symlink whose real target leaves `skill_dir`
/// (or cannot be proven contained). A skill folder may itself be a
/// link; containment is judged against the canonicalised folder.
fn symlink_escapes(skill_dir: &Path, doc: &Path) -> bool {
    let is_link = std::fs::symlink_metadata(doc).is_ok_and(|m| m.file_type().is_symlink());
    if !is_link {
        return false;
    }
    match (std::fs::canonicalize(skill_dir), std::fs::canonicalize(doc)) {
        (Ok(dir), Ok(target)) => !target.starts_with(&dir),
        _ => true,
    }
}

/// Fixed extra time reserved on top of the estimated save duration
/// (rename + directory sync + scheduling slack), in milliseconds.
pub const SAVE_MARGIN_MS: u64 = 50;
/// Default assumed write+fsync throughput (bytes/second) for the
/// save reserve before enough reads have been timed this pass, and
/// the prior-weighting rate for bytes read while loading the
/// previous index (see `measured_throughput`).
const SAVE_THROUGHPUT_DEFAULT_BPS: f64 = 128.0 * 1024.0 * 1024.0;
/// Clamp bounds for the throughput measured from this pass's reads.
const SAVE_THROUGHPUT_MIN_BPS: f64 = 16.0 * 1024.0 * 1024.0;
const SAVE_THROUGHPUT_MAX_BPS: f64 = 512.0 * 1024.0 * 1024.0;

/// Estimated duration to reserve for saving `bytes` bytes at the
/// given throughput. Byte counts here are at most the 128 MiB
/// index cap, exact in f64.
#[must_use]
#[allow(clippy::cast_precision_loss)]
pub fn save_reserve_for(bytes: usize, throughput_bps: f64) -> std::time::Duration {
    std::time::Duration::from_secs_f64(bytes as f64 / throughput_bps)
        + std::time::Duration::from_millis(SAVE_MARGIN_MS)
}

/// Throughput estimate from storage bytes read so far this prompt:
/// this pass's streamed reads plus the previous index bytes read
/// while loading it, over elapsed pass time plus the nominal load
/// time at the default rate (a blended prior, so a fast load does
/// not wildly overestimate). Elapsed also includes CPU building
/// cost, so the estimate errs conservative for pure storage
/// throughput. Clamped to a sane band; falls back to the default
/// until enough bytes have been timed.
#[allow(clippy::cast_precision_loss)]
fn measured_throughput(read_bytes: u64, elapsed: std::time::Duration) -> f64 {
    if read_bytes < 1024 * 1024 || elapsed.as_secs_f64() < 0.01 {
        return SAVE_THROUGHPUT_DEFAULT_BPS;
    }
    (read_bytes as f64 / elapsed.as_secs_f64())
        .clamp(SAVE_THROUGHPUT_MIN_BPS, SAVE_THROUGHPUT_MAX_BPS)
}

/// Approximate serialized size of the assembled entries (header +
/// trailer + per-entry overhead + payloads), for the save reserve.
fn estimated_bytes(assembled: &[OwnedEntry]) -> usize {
    // Per-entry serialized overhead: 2 + 2 + 1 + 48 + 48 + 8 + 4.
    let mut total: usize = crate::index::HEADER_LEN + 8;
    for entry in assembled {
        total = total
            .saturating_add(entry.name.len())
            .saturating_add(entry.dir_name.len())
            .saturating_add(113)
            .saturating_add(entry.payload.len());
    }
    total
}

/// Exact serialized size (header + trailer + per-entry fields +
/// payloads), `None` on overflow.
fn exact_total_bytes(assembled: &[OwnedEntry]) -> Option<usize> {
    let mut total: usize = crate::index::HEADER_LEN.checked_add(8)?;
    for entry in assembled {
        total = total
            .checked_add(entry.name.len())?
            .checked_add(entry.dir_name.len())?
            .checked_add(113)?
            .checked_add(entry.payload.len())?;
    }
    Some(total)
}

/// Bounds for whole-directory mirror equivalence proofs (item 2):
/// at most this many files, this depth, these byte sizes. Anything
/// beyond (or any symlink/special file) is unproven, never guessed.
const MIRROR_MAX_FILES: usize = 256;
const MIRROR_MAX_DEPTH: usize = 4;
const MIRROR_MAX_FILE_BYTES: u64 = 1024 * 1024;
const MIRROR_MAX_TOTAL_BYTES: u64 = 8 * 1024 * 1024;

/// Collects (relative path, full path, len) for every regular file
/// under `root`, sorted by relative path. `None` when the walk is
/// unbounded, hits a symlink/special file, an unreadable entry, or
/// the deadline passes.
fn collect_dir_files(
    root: &Path,
    deadline: Option<Deadline>,
) -> Option<Vec<(PathBuf, PathBuf, u64)>> {
    let mut out: Vec<(PathBuf, PathBuf, u64)> = Vec::new();
    let mut total: u64 = 0;
    let mut stack: Vec<(PathBuf, PathBuf, usize)> = vec![(root.to_path_buf(), PathBuf::new(), 0)];
    while let Some((dir, rel_base, depth)) = stack.pop() {
        if deadline.is_some_and(|d| d.expired()) {
            return None;
        }
        let mut entries: Vec<_> = std::fs::read_dir(&dir)
            .ok()?
            .collect::<Result<_, _>>()
            .ok()?;
        entries.sort_by_key(std::fs::DirEntry::file_name);
        for entry in entries {
            if deadline.is_some_and(|d| d.expired()) {
                return None;
            }
            let file_type = entry.file_type().ok()?;
            let rel = rel_base.join(entry.file_name());
            if file_type.is_symlink() {
                return None;
            } else if file_type.is_dir() {
                if depth >= MIRROR_MAX_DEPTH {
                    return None;
                }
                stack.push((entry.path(), rel, depth + 1));
            } else if file_type.is_file() {
                let len = entry.metadata().ok()?.len();
                total += len;
                if len > MIRROR_MAX_FILE_BYTES || total > MIRROR_MAX_TOTAL_BYTES {
                    return None;
                }
                out.push((rel, entry.path(), len));
                if out.len() > MIRROR_MAX_FILES {
                    return None;
                }
            } else {
                return None;
            }
        }
    }
    out.sort_by(|a, b| a.0.cmp(&b.0));
    Some(out)
}

/// Whole-directory equivalence proof for mirrored skill folders:
/// `Some(true)` only on byte-identical trees (same relative paths,
/// same bytes — SKILL.md, agents/openai.yaml and every sibling
/// resource), `Some(false)` on any proven difference, `None` when
/// equivalence cannot be proven within bounds (symlinks, escapes,
/// unreadable entries, over-budget, deadline). A shared canonical
/// physical directory is trivially equivalent. A hash alone never
/// proves equivalence here.
fn dirs_equivalent(a: &Path, b: &Path, deadline: Option<Deadline>) -> Option<bool> {
    if let (Ok(ca), Ok(cb)) = (std::fs::canonicalize(a), std::fs::canonicalize(b))
        && ca == cb
    {
        return Some(true);
    }
    let files_a = collect_dir_files(a, deadline)?;
    let files_b = collect_dir_files(b, deadline)?;
    if files_a.len() != files_b.len() {
        return Some(false);
    }
    for ((rel_a, path_a, len_a), (rel_b, path_b, len_b)) in files_a.iter().zip(files_b.iter()) {
        if rel_a != rel_b {
            return Some(false);
        }
        if len_a != len_b {
            return Some(false);
        }
        if deadline.is_some_and(|d| d.expired()) {
            return None;
        }
        let bytes_a = std::fs::read(path_a).ok()?;
        let bytes_b = std::fs::read(path_b).ok()?;
        if bytes_a != bytes_b {
            return Some(false);
        }
    }
    Some(true)
}

/// Marker prefix for stored mirror-copy names. The control
/// character cannot appear in a real folder name handed to us by
/// the filesystem enumeration in practice (and valid skill names
/// forbid it), so an ordinary folder literally named `foo~mirror`
/// can never be mistaken for a mirror copy of `foo`. Old indexes
/// with `~mirror` suffix names are discarded anyway by the model
/// version change, and parse here as ordinary entries.
const MIRROR_MARKER_PREFIX: &str = "\u{1}mirror:";

/// The identity a stored entry name belongs to for mirror-group
/// detection in warm verification: enabled entries are their own
/// identity; skipped mirror copies are stored as
/// `{MIRROR_MARKER_PREFIX}{identity}` with an optional `~N`
/// collision suffix.
fn mirror_identity_of(entry: &crate::index::EntryMeta) -> Option<String> {
    if entry.kind == crate::index::KIND_ENABLED {
        return Some(entry.name.clone());
    }
    // Classification is by explicit kind, never by name alone: an
    // ordinary disabled/skipped folder whose name carries the
    // marker prefix is not a mirror copy.
    if entry.kind != KIND_MIRROR {
        return None;
    }
    let rest = entry.name.strip_prefix(MIRROR_MARKER_PREFIX)?;
    if rest.is_empty() {
        return None;
    }
    // Strip a trailing ~<digits> collision suffix, if present.
    if let Some(at) = rest.rfind('~')
        && let Some(digits) = rest.get(at + 1..)
        && !digits.is_empty()
        && digits.bytes().all(|b| b.is_ascii_digit())
    {
        return Some(rest[..at].to_owned());
    }
    Some(rest.to_owned())
}

/// Builds (or continues building) an index over an already-returned
/// enumeration. `scan_complete` reports whether the enumeration
/// visited every folder entry. Reuses stamp-clean previous entries
/// (payloads copied by range, contents not re-validated beyond the
/// section checksum verified at load), hash-checks racy ones, and
/// builds dirty ones until `soft_deadline`, stopping early enough
/// (per `save_deadline` and the save reserve) that the partial
/// result can always be saved within the overall deadline.
/// Why a build pass produced no outcome: the serialized index
/// would exceed the byte cap (`TooLarge`, determined exactly from
/// the assembled entries before writing anything), or a generic
/// failure (`Failed`: no embedded model, or serialization refused
/// an entry the builder should never produce).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BuildFail {
    TooLarge,
    Failed,
}

/// # Errors
/// `TooLarge` when the assembled index would exceed the byte cap;
/// `Failed` when the embedded model is unavailable or serialization
/// refuses an entry. Callers that map errors to `None` (the plain
/// `build_index`) keep the old silent-failure shape.
pub fn build_partial_enumerated(
    enumerated: &[EnumeratedSkill],
    agent: &str,
    scan_complete: bool,
    soft_deadline: Option<Deadline>,
    save_deadline: Option<Deadline>,
    previous: Option<&IndexFile>,
) -> Result<BuildOutcome, BuildFail> {
    build_partial_enumerated_with_cap(
        enumerated,
        agent,
        scan_complete,
        soft_deadline,
        save_deadline,
        previous,
        crate::index::MAX_INDEX_BYTES,
    )
}

#[allow(clippy::too_many_lines)] // one classify/build pass
fn build_partial_enumerated_with_cap(
    enumerated: &[EnumeratedSkill],
    agent: &str,
    scan_complete: bool,
    soft_deadline: Option<Deadline>,
    save_deadline: Option<Deadline>,
    previous: Option<&IndexFile>,
    max_bytes: usize,
) -> Result<BuildOutcome, BuildFail> {
    let model = crate::semantic::Model::embedded().ok_or(BuildFail::Failed)?;
    // Previous entries by folder name: a name may appear once per
    // root, so keep every candidate and match by stamp below.
    let mut prev_by_dir: std::collections::HashMap<&str, Vec<(usize, &crate::index::EntryMeta)>> =
        std::collections::HashMap::new();
    if let Some(prev) = previous {
        for (i, e) in prev.entries().iter().enumerate() {
            prev_by_dir
                .entry(e.dir_name.as_str())
                .or_default()
                .push((i, e));
        }
    }
    let prev_mtime = previous.map_or(u64::MAX, IndexFile::file_mtime_raw);
    let mut used_prev: std::collections::HashSet<usize> = std::collections::HashSet::new();

    let mut assembled: Vec<OwnedEntry> = Vec::new();
    let mut incomplete = !scan_complete;
    // Save-reserve bookkeeping (item 2): bytes streamed this pass
    // and the pass start, for the throughput estimate.
    let pass_start = std::time::Instant::now();
    // Bytes read from storage this prompt while loading the
    // previous index seed the throughput estimate (with a nominal
    // load-time prior added in `save_throughput_now`).
    let prior_bytes: u64 = previous.map_or(0, |p| p.as_bytes().len() as u64);
    let mut read_bytes: u64 = prior_bytes;
    let mut dirty_count: usize = 0;

    for (enum_index, item) in enumerated.iter().enumerate() {
        let (present_kind, present_stamp) = if let Some(stamp) = item.doc_stamp {
            (KIND_ENABLED, stamp)
        } else if let Some(stamp) = item.disabled_stamp {
            (KIND_DISABLED, stamp)
        } else {
            continue;
        };
        // Classify against the previous entry for this folder.
        let mut prefetched: Option<StreamedRead> = None;
        let mut clean_reuse = false;
        let prev_match = prev_by_dir
            .get(item.dir_name.as_str())
            .and_then(|candidates| {
                find_unused(candidates, &used_prev, |e| {
                    e.stamp == present_stamp
                        && e.aux_stamp == item.aux_stamp
                        && e.kind == present_kind
                })
            });
        if let Some((prev_idx, _)) = prev_match {
            used_prev.insert(prev_idx);
        }
        if let Some((prev_idx, prev_entry)) = prev_match {
            let racy = prev_entry.stamp.mtime_raw >= prev_mtime;
            if !racy || present_kind == KIND_DISABLED || prev_entry.kind == KIND_SKIPPED {
                clean_reuse = true;
            } else {
                match read_streaming(&item.doc_path, soft_deadline, MAX_SKILL_BYTES) {
                    Ok(streamed) => {
                        read_bytes += streamed.total_len;
                        if streamed.hash == prev_entry.content_hash {
                            clean_reuse = true;
                        } else {
                            prefetched = Some(streamed);
                        }
                    }
                    // A permanent error falls through to the
                    // dirty path, which stores a skipped entry.
                    Err(StreamFail::Permanent) => {}
                    // Deadline during hash-check: leave dirty for
                    // a later prompt and stop banking progress here.
                    Err(StreamFail::Deadline) => {
                        incomplete = true;
                        continue;
                    }
                }
            }
            if clean_reuse
                && let Some(prev) = previous
                && let Some(payload) = prev.payload(prev_idx)
            {
                assembled.push(OwnedEntry {
                    name: prev_entry.name.clone(),
                    dir_name: item.dir_name.clone(),
                    kind: prev_entry.kind,
                    stamp: prev_entry.stamp,
                    aux_stamp: prev_entry.aux_stamp,
                    content_hash: prev_entry.content_hash,
                    payload: payload.to_vec(),
                    enum_index,
                    root_index: item.root_index,
                });
                continue;
            }
        }

        // Dirty (or hash-check mismatch): build or skip within budget.
        if soft_deadline.is_some_and(|d| d.expired()) {
            incomplete = true;
            continue;
        }
        if present_kind == KIND_DISABLED {
            assembled.push(OwnedEntry {
                name: item.dir_name.clone(),
                dir_name: item.dir_name.clone(),
                kind: KIND_DISABLED,
                stamp: present_stamp,
                aux_stamp: item.aux_stamp,
                content_hash: 0,
                payload: Vec::new(),
                enum_index,
                root_index: item.root_index,
            });
            continue;
        }
        // Save-time reserve (item 2): before building another
        // enabled entry, stop if serialising + writing + fsyncing
        // what we have (at this pass's measured read throughput,
        // clamped) would not fit inside the overall deadline.
        // Reuse pushes above are exempt: they are cheap and must
        // not stall banking of already-built progress. Every pass
        // therefore ends with a saved partial the next prompt
        // resumes from, instead of dying mid-save at the watchdog.
        dirty_count += 1;
        if dirty_count % 16 == 1
            && let Some(save_deadline) = save_deadline
            && save_reserve_for(
                estimated_bytes(&assembled),
                measured_throughput(
                    read_bytes,
                    pass_start.elapsed()
                        + std::time::Duration::from_secs_f64(
                            #[allow(clippy::cast_precision_loss)]
                            {
                                prior_bytes as f64 / SAVE_THROUGHPUT_DEFAULT_BPS
                            },
                        ),
                ),
            ) >= save_deadline.remaining()
        {
            incomplete = true;
            break;
        }
        // Enabled: obtain streamed bytes/hash. A symlinked document
        // whose real target leaves the skill folder is never read:
        // it is stored as a skipped entry instead.
        if item.doc_is_file && symlink_escapes(&item.dir_path, &item.doc_path) {
            assembled.push(kind2_entry(
                item.dir_name.clone(),
                item,
                present_stamp,
                0,
                enum_index,
            ));
            continue;
        }
        let streamed = if let Some(s) = prefetched {
            s
        } else {
            if !item.doc_is_file {
                assembled.push(kind2_entry(
                    item.dir_name.clone(),
                    item,
                    present_stamp,
                    0,
                    enum_index,
                ));
                continue;
            }
            match read_streaming(&item.doc_path, soft_deadline, MAX_SKILL_BYTES) {
                Ok(s) => {
                    read_bytes += s.total_len;
                    s
                }
                // Permanent read error (unreadable, vanished, not a
                // regular file): store a skipped entry so this one
                // file cannot keep the whole index incomplete.
                Err(StreamFail::Permanent) => {
                    assembled.push(kind2_entry(
                        item.dir_name.clone(),
                        item,
                        present_stamp,
                        0,
                        enum_index,
                    ));
                    continue;
                }
                Err(StreamFail::Deadline) => {
                    incomplete = true;
                    continue;
                }
            }
        };
        let Some(owned) = build_enabled_entry(item, agent, model, &streamed, enum_index) else {
            incomplete = true;
            continue;
        };
        // Re-stat: discard if the file changed under us.
        if stamp_of(&item.doc_path) != Some(present_stamp) {
            incomplete = true;
            continue;
        }
        assembled.push(owned);
    }

    // Completeness counts folders processed this pass, not entries
    // stored: duplicate-name handling below may store a folder as a
    // skipped entry, but the folder was still processed.
    let present_count = enumerated
        .iter()
        .filter(|e| e.doc_stamp.is_some() || e.disabled_stamp.is_some())
        .count();

    // Duplicate identities: the same identity name enabled in two
    // folders. Codex keeps both skills (its merge dedupes by path,
    // host_merge.rs) and Claude prefixes later same-named skills, so
    // a bare name cannot tell the picker which folder would be
    // loaded. Such a name is excluded from suggestions (stored as
    // skipped) rather than guessed; other skills are unaffected.
    // Exception: byte-identical mirrors (same content hash) are one
    // skill in several roots — keep the first in root order.
    // Belt and braces: an enabled entry with a non-rule-valid name
    // (however it arose) is downgraded to skipped before the writer
    // sees it, so build_file can never fail because of one entry.
    for entry in &mut assembled {
        if entry.kind == KIND_ENABLED && !valid_skill_name(&entry.name) {
            entry.kind = KIND_SKIPPED;
            entry.payload = Vec::new();
        }
    }
    // Group enabled entries by identity. A group that is one skill
    // mirrored into several roots — same SKILL.md content hash AND
    // whole-directory byte equivalence (openai.yaml policy and
    // every sibling resource included) — keeps its first entry in
    // enumeration order (root order, then folder order) enabled and
    // stores the rest as skipped mirror copies. Any proven
    // difference, or equivalence that cannot be proven within
    // bounds, excludes the name entirely (fail closed for that
    // name only). Mirror-group members are remembered by
    // enumeration index so stored-name claiming can mark skipped
    // copies `{identity}~mirror[~N]` for warm re-verification.
    let mut groups: std::collections::HashMap<String, Vec<usize>> =
        std::collections::HashMap::new();
    for (pos, entry) in assembled.iter().enumerate() {
        if entry.kind == KIND_ENABLED {
            groups.entry(entry.name.clone()).or_default().push(pos);
        }
    }
    let mut mirror_members: std::collections::HashMap<usize, String> =
        std::collections::HashMap::new();
    for (identity, positions) in &groups {
        if positions.len() <= 1 {
            continue;
        }
        let first_hash = assembled[positions[0]].content_hash;
        let same_skill_md = positions
            .iter()
            .all(|&pos| assembled[pos].content_hash == first_hash);
        let first_dir = &enumerated[assembled[positions[0]].enum_index].dir_path;
        let equivalent = same_skill_md
            && positions[1..].iter().all(|&pos| {
                let dir = &enumerated[assembled[pos].enum_index].dir_path;
                dirs_equivalent(first_dir, dir, soft_deadline) == Some(true)
            });
        for (rank, &pos) in positions.iter().enumerate() {
            mirror_members.insert(pos, identity.clone());
            if !(equivalent && rank == 0) {
                assembled[pos].kind = KIND_MIRROR;
                assembled[pos].payload = Vec::new();
            }
        }
    }

    // Stored-name claiming, in (root order, folder order) with
    // enabled entries first: enabled entries keep their identity
    // name; disabled/skipped entries store under their folder name
    // and never claim a name an enabled skill uses (a "~N" suffix
    // keeps every stored name unique). Then sort by stored name for
    // the file layout.
    let mut claim_order: Vec<usize> = (0..assembled.len()).collect();
    claim_order.sort_by(|&a, &b| {
        let (ea, eb) = (&assembled[a], &assembled[b]);
        (ea.kind != KIND_ENABLED)
            .cmp(&(eb.kind != KIND_ENABLED))
            .then_with(|| ea.root_index.cmp(&eb.root_index))
            .then_with(|| ea.dir_name.cmp(&eb.dir_name))
    });
    let mut claimed_names: HashSet<String> = HashSet::new();
    for &i in &claim_order {
        let entry = &mut assembled[i];
        if entry.kind == KIND_ENABLED {
            claimed_names.insert(entry.name.clone());
            continue;
        }
        let base = match mirror_members.get(&i) {
            Some(identity) => format!("{MIRROR_MARKER_PREFIX}{identity}"),
            None => entry.dir_name.clone(),
        };
        let mut stored = base.clone();
        let mut suffix = 2usize;
        while claimed_names.contains(&stored) {
            let tail = format!("~{suffix}");
            let keep = base.len().min(255usize.saturating_sub(tail.len()));
            stored = format!("{}{tail}", &base[..keep]);
            suffix += 1;
        }
        claimed_names.insert(stored.clone());
        entry.name = stored;
    }
    assembled.sort_by(|a, b| a.name.as_bytes().cmp(b.name.as_bytes()));

    let complete = !incomplete && assembled.len() == present_count;
    let new_entries: Vec<NewEntry<'_>> = assembled
        .iter()
        .map(|e| NewEntry {
            name: &e.name,
            dir_name: &e.dir_name,
            kind: e.kind,
            stamp: e.stamp,
            aux_stamp: e.aux_stamp,
            content_hash: e.content_hash,
            payload: &e.payload,
        })
        .collect();
    // Exact byte-cap determination before writing anything: the
    // serialized size of the assembled entries (header + trailer +
    // per-entry fields + payloads) against the cap.
    match exact_total_bytes(&assembled) {
        Some(total) if total <= max_bytes => {}
        _ => return Err(BuildFail::TooLarge),
    }
    // No clone/reparse: the writer serializes validated structs, so
    // the index is constructed directly from them and shares the
    // one buffer with the save path.
    let (bytes, index) = build_file_and_index(&new_entries, complete).ok_or(BuildFail::Failed)?;
    let verified: Vec<VerifiedSkill> = assembled
        .iter()
        .enumerate()
        .filter(|(_, e)| e.kind == KIND_ENABLED)
        .map(|(entry_index, e)| {
            let item = &enumerated[e.enum_index];
            VerifiedSkill {
                entry_index,
                name: e.name.clone(),
                doc_path: item.doc_path.clone(),
                dir_path: item.dir_path.clone(),
            }
        })
        .collect();
    Ok(BuildOutcome {
        index,
        bytes,
        complete,
        verified,
    })
}

/// Enumerates and builds in one call (see `build_partial_enumerated`).
///
/// # Errors
/// Propagates `BuildFail` from enumeration/build (see
/// `build_partial_enumerated`).
pub fn build_partial(
    folders: &[PathBuf],
    agent: &str,
    scan_deadline: Option<Deadline>,
    soft_deadline: Option<Deadline>,
    save_deadline: Option<Deadline>,
    previous: Option<&IndexFile>,
) -> Result<BuildOutcome, BuildFail> {
    let (enumerated, scan_complete, over_limit) =
        enumerate(folders, agent, scan_deadline).ok_or(BuildFail::Failed)?;
    if over_limit {
        return Err(BuildFail::Failed);
    }
    build_partial_enumerated(
        enumerated.as_slice(),
        agent,
        scan_complete,
        soft_deadline,
        save_deadline,
        previous,
    )
}

/// Builds a complete index and returns it with its serialized bytes.
#[must_use]
pub fn build_index(
    folders: &[PathBuf],
    agent: &str,
    deadline: Option<Deadline>,
) -> Option<(IndexFile, std::sync::Arc<Vec<u8>>)> {
    let outcome = build_partial(folders, agent, deadline, deadline, None, None)
        .ok()
        .filter(|o| o.complete)?;
    Some((outcome.index, outcome.bytes))
}

/// Verifies every currently-present skill against a loaded index by
/// stamp equality and the racy rule (no reads). `Some(verified)` only
/// when every present skill is covered cleanly; entries for absent
/// skills are ignored. A racy entry (stored mtime at/after the index
/// file's mtime — including future-dated skills, which are racy
/// against every index forever) fails this stamp-only check.
#[must_use]
pub fn verify_current(
    index: &IndexFile,
    enumerated: &[EnumeratedSkill],
) -> Option<Vec<VerifiedSkill>> {
    verify_inner(index, enumerated, false, None)
}

/// One-to-one candidate matching shared by build classification and
/// warm verification: returns the first candidate (by file order)
/// satisfying `pred` whose entry index is not yet consumed, so two
/// enumerated folders with identical stamps (e.g. one physical
/// directory reached from two roots) can never claim the same
/// previous entry.
fn find_unused<'a>(
    candidates: &[(usize, &'a crate::index::EntryMeta)],
    used: &std::collections::HashSet<usize>,
    pred: impl Fn(&crate::index::EntryMeta) -> bool,
) -> Option<(usize, &'a crate::index::EntryMeta)> {
    candidates
        .iter()
        .find(|(i, e)| !used.contains(i) && pred(e))
        .map(|(i, e)| (*i, *e))
}

/// Like [`verify_current`], but racy entries are verified by
/// streaming their content hash within `deadline` instead of failing:
/// a future-dated skill whose content is unchanged verifies cleanly,
/// so steady state writes nothing (no rebuild every prompt).
#[must_use]
pub fn verify_current_within(
    index: &IndexFile,
    enumerated: &[EnumeratedSkill],
    deadline: Option<Deadline>,
) -> Option<Vec<VerifiedSkill>> {
    verify_inner(index, enumerated, true, deadline)
}

fn verify_inner(
    index: &IndexFile,
    enumerated: &[EnumeratedSkill],
    hash_racy: bool,
    deadline: Option<Deadline>,
) -> Option<Vec<VerifiedSkill>> {
    // Folder names may repeat across roots (item 4): keep every
    // candidate per name and match by kind/stamp/aux below.
    let mut by_dir: std::collections::HashMap<&str, Vec<(usize, &crate::index::EntryMeta)>> =
        std::collections::HashMap::new();
    for (i, e) in index.entries().iter().enumerate() {
        by_dir.entry(e.dir_name.as_str()).or_default().push((i, e));
    }
    // Exact coverage: every index entry must correspond to a present
    // folder, or the catalog changed (skill deleted) and the caller
    // should rebuild (which drops the stale entry on save).
    let present_count = enumerated
        .iter()
        .filter(|e| e.doc_stamp.is_some() || e.disabled_stamp.is_some())
        .count();
    if present_count != index.entry_count() {
        return None;
    }
    let mut verified: Vec<VerifiedSkill> = Vec::new();
    let mut matched_item: Vec<Option<usize>> = vec![None; index.entry_count()];
    let mut used_entries: std::collections::HashSet<usize> = std::collections::HashSet::new();
    for (item_pos, item) in enumerated.iter().enumerate() {
        let (present_kind, present_stamp) = if let Some(stamp) = item.doc_stamp {
            (KIND_ENABLED, stamp)
        } else if let Some(stamp) = item.disabled_stamp {
            (KIND_DISABLED, stamp)
        } else {
            continue;
        };
        let (entry_index, entry) = by_dir.get(item.dir_name.as_str()).and_then(|candidates| {
            find_unused(candidates, &used_entries, |e| {
                let kind_ok = e.kind == present_kind
                    || ((e.kind == KIND_SKIPPED || e.kind == KIND_MIRROR)
                        && (present_kind == KIND_ENABLED || present_kind == KIND_DISABLED));
                kind_ok
                    && e.stamp == present_stamp
                    && e.aux_stamp == item.aux_stamp
                    && (e.kind != KIND_ENABLED || valid_skill_name(&e.name))
            })
        })?;
        used_entries.insert(entry_index);
        if let Some(slot) = matched_item.get_mut(entry_index) {
            *slot = Some(item_pos);
        }
        if present_kind == KIND_ENABLED && entry.kind == KIND_ENABLED && index.is_racy(entry) {
            if !hash_racy {
                return None;
            }
            let Ok(streamed) = read_streaming(&item.doc_path, deadline, 0) else {
                return None;
            };
            if streamed.hash != entry.content_hash {
                return None;
            }
        }
        if entry.kind == KIND_ENABLED {
            verified.push(VerifiedSkill {
                entry_index,
                name: entry.name.clone(),
                doc_path: item.doc_path.clone(),
                dir_path: item.dir_path.clone(),
            });
        }
    }
    // Mirror recheck (item 2): stamp-only freshness cannot see
    // sibling-resource or policy-only edits inside mirrored copies,
    // so for every stored mirror group (enabled identity plus its
    // `~mirror` skipped copies, or an all-skipped group) re-prove
    // whole-directory equivalence within the deadline. Divergence
    // or unproven equivalence fails verification, forcing a rebuild
    // that re-decides the name. Only duplicate-identity groups pay
    // this cost; ordinary catalogues never walk resource trees.
    if hash_racy {
        let mut groups: std::collections::HashMap<String, Vec<usize>> =
            std::collections::HashMap::new();
        for (ei, e) in index.entries().iter().enumerate() {
            if let Some(identity) = mirror_identity_of(e) {
                groups.entry(identity).or_default().push(ei);
            }
        }
        for eis in groups.values() {
            if eis.len() < 2 {
                continue;
            }
            let mut dirs: Vec<&Path> = Vec::with_capacity(eis.len());
            for &ei in eis {
                let Some(Some(item_pos)) = matched_item.get(ei) else {
                    return None;
                };
                dirs.push(enumerated[*item_pos].dir_path.as_path());
            }
            let all_equivalent = dirs[1..]
                .iter()
                .all(|other| dirs_equivalent(dirs[0], other, deadline) == Some(true));
            let has_enabled = eis
                .iter()
                .any(|&ei| index.entries()[ei].kind == KIND_ENABLED);
            // Kept mirror: equivalence must still hold. Excluded
            // group: equivalence must NOT (yet) hold — if the copies
            // have converged, fail verification so the rebuild
            // re-enables the name. Unproven stays excluded either
            // way without forcing rebuild loops.
            if has_enabled && !all_equivalent {
                return None;
            }
            if !has_enabled && all_equivalent {
                return None;
            }
        }
    }
    Some(verified)
}

/// One stored mirror group (item 4): a kept enabled entry plus its
/// equivalent mirror copies. `members` holds every copy's
/// `(document, skill_dir)` paths in entry order, for per-path
/// policy checks: path-specific policy (e.g. a Codex config path
/// selector) can decide differently per copy even when the bytes
/// are identical.
#[derive(Debug, Clone)]
pub struct MirrorGroup {
    pub identity: String,
    /// Entry index of the kept enabled copy.
    pub entry_index: usize,
    pub members: Vec<(PathBuf, PathBuf)>,
}

/// Computes mirror groups for a loaded/built index against the
/// current enumeration, matching entries to folders one-to-one by
/// kind/stamp/aux (the same matching `verify_current_within` uses).
/// Groups without an enabled entry, or with any unmatched entry,
/// are omitted (they cannot be suggested anyway).
#[must_use]
pub fn mirror_groups(index: &IndexFile, enumerated: &[EnumeratedSkill]) -> Vec<MirrorGroup> {
    let mut by_dir: std::collections::HashMap<&str, Vec<(usize, &crate::index::EntryMeta)>> =
        std::collections::HashMap::new();
    for (i, e) in index.entries().iter().enumerate() {
        by_dir.entry(e.dir_name.as_str()).or_default().push((i, e));
    }
    let mut used: std::collections::HashSet<usize> = std::collections::HashSet::new();
    let mut matched_item: Vec<Option<usize>> = vec![None; index.entry_count()];
    for (item_pos, item) in enumerated.iter().enumerate() {
        let (present_kind, present_stamp) = if let Some(stamp) = item.doc_stamp {
            (KIND_ENABLED, stamp)
        } else if let Some(stamp) = item.disabled_stamp {
            (KIND_DISABLED, stamp)
        } else {
            continue;
        };
        let Some(candidates) = by_dir.get(item.dir_name.as_str()) else {
            continue;
        };
        if let Some((entry_index, _entry)) = find_unused(candidates, &used, |e| {
            let kind_ok = e.kind == present_kind
                || ((e.kind == KIND_SKIPPED || e.kind == KIND_MIRROR)
                    && (present_kind == KIND_ENABLED || present_kind == KIND_DISABLED));
            kind_ok
                && e.stamp == present_stamp
                && e.aux_stamp == item.aux_stamp
                && (e.kind != KIND_ENABLED || valid_skill_name(&e.name))
        }) {
            used.insert(entry_index);
            matched_item[entry_index] = Some(item_pos);
        }
    }
    let mut groups: std::collections::HashMap<String, Vec<usize>> =
        std::collections::HashMap::new();
    for (ei, e) in index.entries().iter().enumerate() {
        if let Some(identity) = mirror_identity_of(e) {
            groups.entry(identity).or_default().push(ei);
        }
    }
    let mut out: Vec<MirrorGroup> = Vec::new();
    for (identity, eis) in groups {
        if eis.len() < 2 {
            continue;
        }
        let Some(entry_index) = eis
            .iter()
            .copied()
            .find(|&ei| index.entries()[ei].kind == KIND_ENABLED)
        else {
            continue;
        };
        let mut members: Vec<(PathBuf, PathBuf)> = Vec::with_capacity(eis.len());
        let mut complete = true;
        for &ei in &eis {
            if let Some(item_pos) = matched_item.get(ei).copied().flatten() {
                let item = &enumerated[item_pos];
                members.push((item.doc_path.clone(), item.dir_path.clone()));
            } else {
                complete = false;
                break;
            }
        }
        if complete {
            out.push(MirrorGroup {
                identity,
                entry_index,
                members,
            });
        }
    }
    out
}

/// The on-disk location of one agent's index: `picker/index/AGENT.bin`.
#[must_use]
pub fn index_path(picker_dir: &Path, agent: &str) -> PathBuf {
    picker_dir.join("index").join(format!("{agent}.bin"))
}

fn is_symlink(path: &Path) -> bool {
    std::fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink())
}

/// Removes leftover `.tmp-*` files from an interrupted earlier save,
/// bounded to a few entries.
fn cleanup_stale_temps(index_dir: &Path) {
    let Ok(read_dir) = std::fs::read_dir(index_dir) else {
        return;
    };
    for entry in read_dir.filter_map(Result::ok).take(128) {
        let name = entry.file_name().to_string_lossy().into_owned();
        if name.starts_with(".tmp-") {
            let path = entry.path();
            if std::fs::symlink_metadata(&path).is_ok_and(|m| m.is_file()) {
                let _ = std::fs::remove_file(&path);
            }
        }
    }
}

/// Saves one index file by writing a temporary file in the same
/// directory, syncing it, and renaming it over the target (then
/// syncing the directory on Unix), so a concurrent reader sees either
/// the old complete file or the new complete file, never a partial
/// one. The deadline is checked between write chunks and again before
/// the rename: an expired deadline removes the temp file and leaves
/// the previous index untouched. Symlinked picker or index
/// directories are refused.
#[must_use]
pub fn save_index(
    picker_dir: &Path,
    agent: &str,
    bytes: &[u8],
    deadline: Option<Deadline>,
) -> bool {
    let index_dir = picker_dir.join("index");
    if !roots::ensure_private_dir(picker_dir) || !roots::ensure_private_dir(&index_dir) {
        return false;
    }
    cleanup_stale_temps(&index_dir);
    let target = index_path(picker_dir, agent);
    let mut opened: Option<(PathBuf, std::fs::File)> = None;
    for attempt in 0..5u32 {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0, |d| d.as_nanos());
        let temp = index_dir.join(format!(".tmp-{}-{nanos}-{attempt}", std::process::id()));
        let mut options = std::fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        match options.open(&temp) {
            Ok(file) => {
                opened = Some((temp, file));
                break;
            }
            Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => {}
            Err(_) => return false,
        }
    }
    let Some((temp, mut file)) = opened else {
        return false;
    };
    let result = (|| -> std::io::Result<()> {
        for chunk in bytes.chunks(262_144) {
            if deadline.is_some_and(|d| d.expired()) {
                return Err(std::io::Error::new(
                    std::io::ErrorKind::TimedOut,
                    "deadline",
                ));
            }
            file.write_all(chunk)?;
        }
        file.flush()?;
        file.sync_all()?;
        drop(file);
        if deadline.is_some_and(|d| d.expired()) {
            return Err(std::io::Error::new(
                std::io::ErrorKind::TimedOut,
                "deadline",
            ));
        }
        std::fs::rename(&temp, &target)
    })();
    if result.is_err() {
        let _ = std::fs::remove_file(&temp);
        return false;
    }
    #[cfg(unix)]
    if let Ok(dir) = std::fs::File::open(&index_dir) {
        let _ = dir.sync_all();
    }
    true
}

/// Re-serializes a loaded index with the COMPLETE flag set (same
/// entries, same order). Used to repair an incomplete file whose
/// every present skill verifies: one rewrite makes it rankable
/// instead of staying silent forever.
#[must_use]
pub fn complete_bytes(index: &IndexFile) -> Option<Vec<u8>> {
    let entries: Vec<NewEntry<'_>> = index
        .entries()
        .iter()
        .enumerate()
        .map(|(i, e)| {
            Some(NewEntry {
                name: &e.name,
                dir_name: &e.dir_name,
                kind: e.kind,
                stamp: e.stamp,
                aux_stamp: e.aux_stamp,
                content_hash: e.content_hash,
                payload: index.payload(i)?,
            })
        })
        .collect::<Option<Vec<_>>>()?;
    build_file(&entries, true)
}

/// Loads the saved index for one agent, refusing a symlinked picker
/// or index directory or a symlinked index file (`IndexFile::load`
/// checks the file itself and verifies its checksum).
#[must_use]
pub fn load_saved(picker_dir: &Path, agent: &str) -> Option<IndexFile> {
    let index_dir = picker_dir.join("index");
    if is_symlink(picker_dir) || is_symlink(&index_dir) {
        return None;
    }
    IndexFile::load(&index_path(picker_dir, agent))
}

/// Read-only facts about the saved index for `sneck picker status`
/// (see CONTRACT.md). Never builds or creates anything.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IndexInfo {
    pub exists: bool,
    pub format_version: Option<u32>,
    pub skills: Option<usize>,
    pub built_skills: Option<usize>,
    pub total_skills: Option<usize>,
    pub built_at: Option<i64>,
    pub fresh: Option<bool>,
    /// Diagnostic code when the catalogue/index needs attention:
    /// `too_many_skills` (over the 5,000 catalogue cap),
    /// `index_too_large` (saved file exceeds the reader cap), or
    /// `building` (index incomplete/corrupt/absent while candidate
    /// skills exist). `None` when healthy.
    pub problem: Option<&'static str>,
    /// The per-agent catalogue cap (`SKILL_LIMIT`).
    pub skill_limit: usize,
}

/// Reads only the first bytes of the index file for its magic version.
fn peek_format_version(path: &Path) -> Option<u32> {
    let metadata = std::fs::symlink_metadata(path).ok()?;
    if !metadata.is_file() {
        return None;
    }
    let mut file = std::fs::File::open(path).ok()?;
    let mut buf = [0u8; 16];
    let mut read = 0usize;
    while read < buf.len() {
        let n = file.read(&mut buf[read..]).ok()?;
        if n == 0 {
            break;
        }
        read += n;
    }
    if read < 8 || &buf[..7] != b"SNCKIDX" || !buf[7].is_ascii_digit() {
        return None;
    }
    Some(u32::from(buf[7] - b'0'))
}

/// Present catalogue size for `totalSkills`: enumerated folders
/// with a `SKILL.md` (disabled-only folders are not built entries).
fn catalogue_total(enumerated: &[EnumeratedSkill]) -> usize {
    enumerated.iter().filter(|e| e.doc_stamp.is_some()).count()
}

fn info_from_loaded(index: &IndexFile, exists: bool, format_version: Option<u32>) -> IndexInfo {
    IndexInfo {
        exists,
        format_version,
        skills: Some(index.enabled_entries().len()),
        built_skills: Some(index.built_entry_count()),
        total_skills: Some(index.enabled_entries().len()),
        built_at: (index.built_at_unix_ns() > 0).then(|| index.built_at_unix_ns() / 1_000_000_000),
        fresh: None,
        problem: None,
        skill_limit: SKILL_LIMIT,
    }
}

#[must_use]
pub fn index_info(picker_dir: &Path, agent: &str) -> IndexInfo {
    index_info_for(picker_dir, agent, &roots::skill_folders(agent))
}

#[must_use]
pub fn index_info_for(picker_dir: &Path, agent: &str, folders: &[PathBuf]) -> IndexInfo {
    let path = index_path(picker_dir, agent);
    let exists = std::fs::symlink_metadata(&path).is_ok();
    let enumerated = enumerate(folders, agent, None);
    // `building` counts disabled candidates too: any claimed folder
    // (enabled or disabled document) means skills exist that a
    // missing/corrupt/incomplete index does not cover. This does
    // not change totalSkills, which stays the doc-present count.
    let (has_candidates, over_limit) = match &enumerated {
        Some((v, _complete, over)) => (!v.is_empty(), *over),
        None => (false, false),
    };
    let bounded_total = enumerated.as_ref().map(|(v, _c, _o)| v.len());
    if !exists {
        return IndexInfo {
            exists,
            format_version: None,
            skills: None,
            built_skills: None,
            total_skills: if over_limit { bounded_total } else { None },
            built_at: None,
            fresh: None,
            problem: if over_limit {
                Some("too_many_skills")
            } else if has_candidates {
                Some("building")
            } else {
                None
            },
            skill_limit: SKILL_LIMIT,
        };
    }
    let format_version = peek_format_version(&path);
    let Some(index) = load_saved(picker_dir, agent) else {
        let too_large = std::fs::symlink_metadata(&path)
            .is_ok_and(|m| m.len() > crate::index::MAX_INDEX_BYTES as u64);
        return IndexInfo {
            exists,
            format_version,
            skills: None,
            built_skills: None,
            total_skills: if over_limit { bounded_total } else { None },
            built_at: None,
            fresh: None,
            problem: if over_limit {
                Some("too_many_skills")
            } else if too_large {
                Some("index_too_large")
            } else if has_candidates {
                Some("building")
            } else {
                None
            },
            skill_limit: SKILL_LIMIT,
        };
    };
    let mut info = info_from_loaded(&index, exists, format_version);
    // totalSkills is the current catalogue count (folders with a
    // SKILL.md in this enumeration), not the stored entry count, so
    // builtSkills < totalSkills really means some present skill has
    // no built entry in this file yet. Over the cap it reports the
    // bounded enumeration length (at least 5,001), never an exact
    // catalogue size beyond the stop point.
    if let Some((enumerated, _complete, _over)) = &enumerated {
        info.total_skills = Some(if over_limit {
            enumerated.len()
        } else {
            catalogue_total(enumerated)
        });
        info.fresh = Some(verify_current_within(&index, enumerated, None).is_some());
    }
    info.problem = if over_limit {
        Some("too_many_skills")
    } else if !index.complete() && has_candidates {
        Some("building")
    } else {
        None
    };
    info
}

#[must_use]
pub fn self_check_index(picker_dir: &Path, agent: &str) -> (bool, IndexInfo) {
    let path = index_path(picker_dir, agent);
    let exists = std::fs::symlink_metadata(&path).is_ok();
    let format_version = if exists {
        peek_format_version(&path)
    } else {
        None
    };
    let Some(index) = load_saved(picker_dir, agent) else {
        return (
            false,
            IndexInfo {
                exists,
                format_version,
                skills: None,
                built_skills: None,
                total_skills: None,
                built_at: None,
                fresh: None,
                problem: None,
                skill_limit: SKILL_LIMIT,
            },
        );
    };
    let mut info = info_from_loaded(&index, exists, format_version);
    let folders = roots::skill_folders(agent);
    let enumerated = enumerate(&folders, agent, None).map(|(e, _complete, _over)| e);
    info.fresh = enumerated
        .as_ref()
        .map(|e| verify_current_within(&index, e, None).is_some());
    if let Some(enumerated) = &enumerated {
        info.total_skills = Some(catalogue_total(enumerated));
    }
    let entries_ok = index.entries().iter().enumerate().all(|(i, e)| {
        e.kind != KIND_ENABLED
            || (valid_skill_name(&e.name)
                && index
                    .payload(i)
                    .is_some_and(|p| crate::semantic::SkillEntry::from_bytes(p).is_ok()))
    });
    (index.complete() && entries_ok, info)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64, Ordering};

    static COUNTER: AtomicU64 = AtomicU64::new(0);

    fn temp_dir(tag: &str) -> PathBuf {
        let n = COUNTER.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!(
            "sneck-pick-build-test-{}-{tag}-{n}",
            std::process::id()
        ));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("temp dir");
        dir
    }

    fn write_skill(folder: &Path, dir_name: &str, text: &str) -> PathBuf {
        let dir = folder.join(dir_name);
        std::fs::create_dir_all(&dir).expect("skill dir");
        let doc = dir.join("SKILL.md");
        std::fs::write(&doc, text).expect("write skill");
        doc
    }

    fn good(name: &str, desc: &str, body: &str) -> String {
        format!("---\nname: {name}\ndescription: {desc}\n---\n{body}\n")
    }

    fn enabled_names(index: &IndexFile) -> Vec<&str> {
        index
            .entries()
            .iter()
            .filter(|e| e.kind == KIND_ENABLED)
            .map(|e| e.name.as_str())
            .collect()
    }

    fn enumerated(folders: &[PathBuf], agent: &str) -> Vec<EnumeratedSkill> {
        enumerate(folders, agent, None).expect("enumerate").0
    }

    #[test]
    fn scans_valid_and_skips_bad() {
        let base = temp_dir("scan");
        let folder = base.join("skills");
        write_skill(
            &folder,
            "pdf-tools",
            &good("pdf-tools", "Make PDF files", "pdf body token"),
        );
        write_skill(
            &folder,
            "disabled",
            "---\nname: disabled\ndescription: Hidden\ndisable-model-invocation: true\n---\nB\n",
        );
        write_skill(
            &folder,
            "malformed",
            "---\nname: malformed\ndescription: d\n",
        );
        write_skill(&folder, "noname-desc", "---\nname: nodesc\n---\nB\n");
        write_skill(&folder, "bad-name", &good("has space", "Desc", "B"));
        write_skill(&folder, "plain-jane", "no frontmatter at all");
        write_skill(&folder, "colon-name", &good("with:colon", "Desc", "B"));
        write_skill(&folder, "dot-name", &good(".hidden", "Desc", "B"));
        std::fs::create_dir_all(folder.join("empty-dir")).expect("empty");
        std::fs::write(folder.join("a-file.txt"), b"x").expect("file");
        let (index, _) =
            build_index(std::slice::from_ref(&folder), "claude-code", None).expect("build");
        assert_eq!(enabled_names(&index), vec!["pdf-tools"]);
        assert!(index.complete());
        assert_eq!(index.built_entry_count(), 1);
        let enumerated = enumerated(std::slice::from_ref(&folder), "claude-code");
        assert!(verify_current(&index, &enumerated).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn policy_does_not_affect_build_content() {
        // Settings policy is applied at rank time, never baked into
        // the index: a policy-off skill is still built.
        let base = temp_dir("policyfree");
        let folder = base.join("skills");
        write_skill(
            &folder,
            "pdf-tools",
            &good("pdf-tools", "Make PDF files", "body"),
        );
        let (index, _) =
            build_index(std::slice::from_ref(&folder), "claude-code", None).expect("build");
        assert_eq!(enabled_names(&index), vec!["pdf-tools"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn empty_or_file_entry_in_earlier_root_does_not_claim_name() {
        // Item 5 repro: an empty folder (or a plain file) named
        // `alpha` in the first root must not hide the real skill in
        // the second root. A name is claimed only once the folder
        // yields a document.
        let base = temp_dir("claim");
        let first = base.join("first");
        let second = base.join("second");
        std::fs::create_dir_all(first.join("alpha")).expect("empty dir");
        std::fs::write(first.join("beta"), "not a directory").expect("file");
        write_skill(&second, "alpha", &good("alpha", "Real alpha", "B"));
        write_skill(&second, "beta", &good("beta", "Real beta", "B"));
        let folders = [first, second];
        let enumerated = enumerated(&folders, "codex");
        let names: Vec<&str> = enumerated.iter().map(|e| e.dir_name.as_str()).collect();
        assert_eq!(names, vec!["alpha", "beta"]);
        assert!(enumerated.iter().all(|e| e.doc_stamp.is_some()));
        let (index, _) = build_index(&folders, "codex", None).expect("build");
        assert_eq!(enabled_names(&index), vec!["alpha", "beta"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn duplicate_identity_two_folders_complete_and_excluded() {
        // Item 2 repro: two folders enabled under the same identity
        // name must not make the index permanently incomplete, and
        // must not silence every other skill. The duplicated name is
        // excluded from suggestions (Codex keeps both skills; a bare
        // name cannot disambiguate), other skills still build.
        let base = temp_dir("dupident");
        let folder = base.join("skills");
        write_skill(&folder, "alpha-one", &good("alpha", "Alpha one", "B"));
        write_skill(&folder, "alpha-two", &good("alpha", "Alpha two", "B"));
        write_skill(&folder, "beta", &good("beta", "Beta topic", "B"));
        let folders = [folder];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        let index = &outcome.index;
        assert!(outcome.complete, "duplicate identity must still complete");
        assert!(index.complete());
        assert_eq!(enabled_names(index), vec!["beta"]);
        assert_eq!(
            outcome
                .verified
                .iter()
                .map(|v| v.name.as_str())
                .collect::<Vec<_>>(),
            vec!["beta"]
        );
        // Steady state: the saved index verifies fresh (no rebuild loop).
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current(index, &enumerated).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn disabled_folder_does_not_shadow_enabled_identity() {
        // Item 2 repro: a disabled folder named `alpha` must not
        // shadow an enabled skill whose identity is alpha.
        let base = temp_dir("disableshadow");
        let folder = base.join("skills");
        let disabled = folder.join("alpha");
        std::fs::create_dir_all(&disabled).expect("dir");
        std::fs::write(
            disabled.join("SKILL.md.disabled"),
            good("alpha", "Disabled alpha", "B"),
        )
        .expect("write disabled");
        write_skill(&folder, "beta", &good("alpha", "Enabled alpha", "B"));
        let folders = [folder];
        let (index, _) = build_index(&folders, "codex", None).expect("build");
        assert!(index.complete());
        assert_eq!(enabled_names(&index), vec!["alpha"]);
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current(&index, &enumerated).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn invalid_frontmatter_names_become_skipped_not_unbuildable() {
        // Item 3 repro: each of these identities is invalid; every
        // folder must become a skipped entry under its folder name
        // and the good skill must still build a complete index.
        let base = temp_dir("badident");
        let folder = base.join("skills");
        let long_name = "x".repeat(300);
        for (dir, identity) in [
            ("evil-one", "../../evil"),
            ("evil-two", "."),
            ("evil-three", "bad/slash"),
            ("evil-four", long_name.as_str()),
        ] {
            write_skill(
                &folder,
                dir,
                &format!("---\nname: {identity}\ndescription: Bad identity skill\n---\nB\n"),
            );
        }
        write_skill(&folder, "beta", &good("beta", "Beta topic", "B"));
        let folders = [folder];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["beta"]);
        let skipped: Vec<&str> = outcome
            .index
            .entries()
            .iter()
            .filter(|e| e.kind == KIND_SKIPPED)
            .map(|e| e.dir_name.as_str())
            .collect();
        assert_eq!(
            skipped,
            vec!["evil-four", "evil-one", "evil-three", "evil-two"]
        );
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current(&outcome.index, &enumerated).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn unreadable_document_becomes_skipped_not_incomplete() {
        // Item 4 repro: a chmod 000 SKILL.md is a permanent read
        // error; it must become a skipped entry so the index can
        // complete and other skills stay suggestible.
        use std::os::unix::fs::PermissionsExt;
        let base = temp_dir("unreadable");
        let folder = base.join("skills");
        let doc = write_skill(&folder, "alpha", &good("alpha", "Alpha topic", "B"));
        write_skill(&folder, "beta", &good("beta", "Beta topic", "B"));
        std::fs::set_permissions(&doc, std::fs::Permissions::from_mode(0o000)).expect("chmod");
        let outcome = build_partial(
            std::slice::from_ref(&folder),
            "codex",
            None,
            None,
            None,
            None,
        )
        .expect("build");
        let _ = std::fs::set_permissions(&doc, std::fs::Permissions::from_mode(0o644));
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["beta"]);
        let skipped: Vec<&str> = outcome
            .index
            .entries()
            .iter()
            .filter(|e| e.kind == KIND_SKIPPED)
            .map(|e| e.dir_name.as_str())
            .collect();
        assert_eq!(skipped, vec!["alpha"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn future_dated_skill_verifies_by_hash_without_rebuild() {
        // Item 7 repro: a skill whose mtime is in the future (clock
        // moved back) is "racy" against every index file forever.
        // Stamp-only verify must refuse it, but hash-checking within
        // a deadline must verify it so steady state writes nothing.
        let base = temp_dir("futuremtime");
        let folder = base.join("skills");
        let doc = write_skill(&folder, "alpha", &good("alpha", "Alpha topic", "B"));
        let status = std::process::Command::new("touch")
            .arg("-d")
            .arg("2030-01-01 00:00:00")
            .arg(&doc)
            .status()
            .expect("touch");
        assert!(status.success());
        let outcome = build_partial(
            std::slice::from_ref(&folder),
            "codex",
            None,
            None,
            None,
            None,
        )
        .expect("build");
        let picker = base.join("picker");
        assert!(save_index(&picker, "codex", &outcome.bytes, None));
        // Reloaded from disk so the index file's real mtime applies.
        let index = load_saved(&picker, "codex").expect("load");
        let enumerated = enumerated(std::slice::from_ref(&folder), "codex");
        assert!(verify_current(&index, &enumerated).is_none());
        let verified = verify_current_within(&index, &enumerated, None).expect("hash-verified");
        assert_eq!(verified.len(), 1);
        // Item 5: index-info `fresh` uses the same hash-checking
        // verify as the hook, so it agrees (true here).
        let info = index_info_for(&picker, "codex", std::slice::from_ref(&folder));
        assert_eq!(info.fresh, Some(true));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn mirrored_identical_skill_in_two_roots_stays_enabled() {
        // Same folder + identity + byte-identical content in two
        // roots is one skill mirrored (the normal Codex setup):
        // keep the first by root order instead of excluding it.
        // Differing content under one identity stays excluded
        // (see same_folder_and_identity_in_two_roots_is_excluded).
        let base = temp_dir("mirrorident");
        let first = base.join("agents-skills");
        let second = base.join("codex-skills");
        let doc = good("alpha-skill", "Alpha mirrored skill", "identical body");
        write_skill(&first, "shared-folder", &doc);
        write_skill(&second, "shared-folder", &doc);
        write_skill(&second, "beta", &good("beta", "Beta topic", "B"));
        let folders = [first, second];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["alpha-skill", "beta"]);
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current(&outcome.index, &enumerated).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn mirrored_dirs_with_identical_siblings_stay_enabled() {
        let base = temp_dir("mirrorsib");
        let first = base.join("r1");
        let second = base.join("r2");
        for root in [&first, &second] {
            write_skill(
                root,
                "shared",
                &good("alpha-skill", "Alpha skill", "identical body"),
            );
            let refs = root.join("shared").join("references");
            std::fs::create_dir_all(&refs).expect("refs");
            std::fs::write(refs.join("note.md"), "same resource bytes").expect("note");
        }
        let outcome =
            build_partial(&[first, second], "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["alpha-skill"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn mirror_aux_policy_difference_excluded_both_orders() {
        // Identical SKILL.md but different agents/openai.yaml: the
        // implicit-use policy differs, so equivalence must fail in
        // either root order.
        for swap in [false, true] {
            let base = temp_dir("mirroraux");
            let r1 = base.join("r1");
            let r2 = base.join("r2");
            let (plain, with_aux) = if swap { (&r2, &r1) } else { (&r1, &r2) };
            let doc = good("alpha-skill", "Alpha skill", "identical body");
            write_skill(plain, "shared", &doc);
            write_skill(with_aux, "shared", &doc);
            let agents = with_aux.join("shared").join("agents");
            std::fs::create_dir_all(&agents).expect("agents");
            std::fs::write(
                agents.join("openai.yaml"),
                "policy:\n  allow_implicit_invocation: false\n",
            )
            .expect("aux");
            let outcome = build_partial(&[r1, r2], "codex", None, None, None, None).expect("build");
            assert!(outcome.complete, "swap={swap}");
            assert_eq!(
                enabled_names(&outcome.index),
                [] as [&str; 0],
                "swap={swap}: differing aux policy must exclude"
            );
            let _ = std::fs::remove_dir_all(&base);
        }
    }

    #[test]
    fn mirror_sibling_divergence_detected_on_warm_index() {
        // Warm index kept the mirror enabled; editing only a
        // sibling resource in the second copy must invalidate the
        // decision before the next suggestion.
        let base = temp_dir("mirrorwarm");
        let r1 = base.join("r1");
        let r2 = base.join("r2");
        for root in [&r1, &r2] {
            write_skill(
                root,
                "shared",
                &good("alpha-skill", "Alpha skill", "identical body"),
            );
            std::fs::write(root.join("shared").join("data.txt"), "v1 bytes").expect("data");
        }
        let folders = [r1.clone(), r2.clone()];
        let first = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert_eq!(enabled_names(&first.index), vec!["alpha-skill"]);
        std::fs::write(r2.join("shared").join("data.txt"), "v2 bytes changed").expect("edit");
        let enumerated = enumerated(&folders, "codex");
        assert!(
            verify_current_within(&first.index, &enumerated, None).is_none(),
            "warm verify must recheck mirror equivalence"
        );
        let rebuilt = build_partial(&folders, "codex", None, None, None, Some(&first.index))
            .expect("rebuild");
        assert_eq!(enabled_names(&rebuilt.index), [] as [&str; 0]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn mirror_convergence_on_warm_index() {
        // Previously excluded (siblings differ); making the second
        // copy identical (sibling-only edit) must be noticed on the
        // warm index and re-enable the name after rebuild.
        let base = temp_dir("mirrorconv");
        let r1 = base.join("r1");
        let r2 = base.join("r2");
        for root in [&r1, &r2] {
            write_skill(
                root,
                "shared",
                &good("alpha-skill", "Alpha skill", "identical body"),
            );
        }
        std::fs::write(r1.join("shared").join("data.txt"), "shared bytes").expect("data1");
        std::fs::write(r2.join("shared").join("data.txt"), "different bytes").expect("data2");
        let folders = [r1.clone(), r2.clone()];
        let first = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert_eq!(enabled_names(&first.index), [] as [&str; 0]);
        std::fs::write(r2.join("shared").join("data.txt"), "shared bytes").expect("converge");
        let enumerated = enumerated(&folders, "codex");
        assert!(
            verify_current_within(&first.index, &enumerated, None).is_none(),
            "warm verify must notice convergence"
        );
        let rebuilt = build_partial(&folders, "codex", None, None, None, Some(&first.index))
            .expect("rebuild");
        assert_eq!(enabled_names(&rebuilt.index), vec!["alpha-skill"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn mirror_with_symlink_resource_excluded() {
        // A symlinked resource in one copy cannot be proven
        // equivalent within bounds: exclude only that name.
        let base = temp_dir("mirrorlink");
        let r1 = base.join("r1");
        let r2 = base.join("r2");
        for root in [&r1, &r2] {
            write_skill(
                root,
                "shared",
                &good("alpha-skill", "Alpha skill", "identical body"),
            );
        }
        std::fs::write(base.join("outside.txt"), "outside bytes").expect("outside");
        std::os::unix::fs::symlink(base.join("outside.txt"), r2.join("shared").join("link.txt"))
            .expect("symlink");
        std::fs::write(r1.join("shared").join("link.txt"), "outside bytes").expect("real copy");
        write_skill(&r2, "beta", &good("beta", "Beta topic", "B"));
        let outcome = build_partial(&[r1, r2], "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["beta"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn mirror_shared_canonical_directory_enabled() {
        // Second root's folder is a symlink to the first root's
        // folder: one physical directory, trivially equivalent.
        let base = temp_dir("mirrorsame");
        let r1 = base.join("r1");
        let r2 = base.join("r2");
        write_skill(
            &r1,
            "shared",
            &good("alpha-skill", "Alpha skill", "identical body"),
        );
        std::fs::create_dir_all(&r2).expect("r2");
        std::os::unix::fs::symlink(r1.join("shared"), r2.join("shared")).expect("folder link");
        let outcome = build_partial(&[r1, r2], "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["alpha-skill"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn catalogue_cap_boundaries() {
        // Item 1: 0 / 1 / 4,999 / 5,000 candidates are fine; the
        // 5,001st stops enumeration with over_limit set and a
        // bounded count of exactly 5,001. Empty folders never
        // consume a slot; disabled documents do.
        let base = temp_dir("capbound");
        let folder = base.join("skills");
        let dir = |name: &str| folder.join(name);
        std::fs::create_dir_all(&folder).expect("root");
        let (v, _c, over) = enumerate(std::slice::from_ref(&folder), "codex", None).expect("enum0");
        assert!(v.is_empty() && !over);
        write_skill(&folder, "one", &good("one", "One topic", "B"));
        std::fs::create_dir_all(dir("empty-folder")).expect("empty");
        std::fs::create_dir_all(dir("disabled-one")).expect("disabled dir");
        std::fs::write(
            dir("disabled-one").join("SKILL.md.disabled"),
            good("disabled-one", "Disabled topic", "B"),
        )
        .expect("disabled doc");
        let (v, _c, over) = enumerate(std::slice::from_ref(&folder), "codex", None).expect("enum1");
        assert_eq!(v.len(), 2, "empty folder must not consume a slot");
        assert!(!over);
        // Fill to exactly 5,000 candidates (2 already present: one
        // enabled, one disabled-only; the empty folder is free).
        for i in 0..(SKILL_LIMIT - 2) {
            write_skill(
                &folder,
                &format!("filler-{i:04}"),
                &good("filler", "Filler", "B"),
            );
        }
        let (v, _c, over) =
            enumerate(std::slice::from_ref(&folder), "codex", None).expect("enum5000");
        assert_eq!(v.len(), SKILL_LIMIT);
        assert!(!over);
        write_skill(&folder, "one-too-many", &good("extra", "Extra", "B"));
        let (v, _c, over) =
            enumerate(std::slice::from_ref(&folder), "codex", None).expect("enum5001");
        assert!(over);
        assert_eq!(
            v.len(),
            SKILL_LIMIT + 1,
            "bounded count reports at least 5001"
        );
        // Shrinking back under the limit recovers.
        std::fs::remove_dir_all(dir("one-too-many")).expect("remove extra");
        std::fs::remove_dir_all(dir("filler-0000")).expect("remove filler");
        let (v, _c, over) =
            enumerate(std::slice::from_ref(&folder), "codex", None).expect("enum4999");
        assert_eq!(v.len(), SKILL_LIMIT - 1);
        assert!(!over);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn shared_physical_dir_verifies_warm_without_churn() {
        // Item 2: two roots pointing at one physical folder have
        // identical stamps; matching must be one-to-one so the warm
        // index verifies (and re-verifies) instead of rebuilding.
        let base = temp_dir("sharedwarm");
        let r1 = base.join("r1");
        let r2 = base.join("r2");
        write_skill(
            &r1,
            "shared",
            &good("alpha-skill", "Alpha skill", "identical body"),
        );
        std::fs::create_dir_all(&r2).expect("r2");
        std::os::unix::fs::symlink(r1.join("shared"), r2.join("shared")).expect("folder link");
        let folders = [r1, r2];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        let picker = base.join("picker");
        assert!(save_index(&picker, "codex", &outcome.bytes, None));
        let loaded = load_saved(&picker, "codex").expect("load");
        for _ in 0..2 {
            let enumerated = enumerated(&folders, "codex");
            let verified = verify_current_within(&loaded, &enumerated, None)
                .expect("warm verify must succeed repeatedly");
            assert_eq!(verified.len(), 1);
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn ordinary_folder_ending_tilde_mirror_is_not_a_mirror_copy() {
        // Item 2: a real disabled folder literally named
        // `foo~mirror` must not be mistaken for a mirror copy of
        // the enabled skill `foo`.
        let base = temp_dir("tildemirror");
        let folder = base.join("skills");
        let disabled = folder.join("foo~mirror");
        std::fs::create_dir_all(&disabled).expect("dir");
        std::fs::write(
            disabled.join("SKILL.md.disabled"),
            good("foo", "Disabled foo", "B"),
        )
        .expect("disabled doc");
        write_skill(&folder, "bar", &good("foo", "Enabled foo", "B"));
        let folders = [folder];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["foo"]);
        let picker = base.join("picker");
        assert!(save_index(&picker, "codex", &outcome.bytes, None));
        let loaded = load_saved(&picker, "codex").expect("load");
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current_within(&loaded, &enumerated, None).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn oversized_output_is_too_large_not_failure() {
        // Item 5: with an injected small byte cap, a build whose
        // serialized output would exceed it reports TooLarge
        // (distinct from generic failure), while the same build
        // under the real cap succeeds.
        let base = temp_dir("toolarge");
        let folder = base.join("skills");
        for i in 0..8 {
            write_skill(
                &folder,
                &format!("big-{i}"),
                &good("big", "Big topic words here", "body words go here now"),
            );
        }
        let enumerated = enumerated(std::slice::from_ref(&folder), "codex");
        let outcome =
            build_partial_enumerated_with_cap(&enumerated, "codex", true, None, None, None, 64);
        assert!(matches!(outcome, Err(BuildFail::TooLarge)));
        let outcome = build_partial_enumerated_with_cap(
            &enumerated,
            "codex",
            true,
            None,
            None,
            None,
            crate::index::MAX_INDEX_BYTES,
        )
        .expect("under real cap");
        assert!(outcome.complete);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn building_problem_counts_disabled_candidates() {
        // Item 5: a catalogue of only disabled skills still reports
        // `building` when the index is absent (totalSkills stays the
        // doc-present count, i.e. null here like other missing cases).
        let base = temp_dir("buildingdisabled");
        let folder = base.join("skills");
        let dir = folder.join("off-skill");
        std::fs::create_dir_all(&dir).expect("dir");
        std::fs::write(
            dir.join("SKILL.md.disabled"),
            good("off-skill", "Disabled topic", "B"),
        )
        .expect("doc");
        let picker = base.join("picker");
        let info = index_info_for(&picker, "codex", std::slice::from_ref(&folder));
        assert!(!info.exists);
        assert_eq!(info.problem, Some("building"));
        assert_eq!(info.skill_limit, SKILL_LIMIT);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn ordinary_marker_named_disabled_folder_not_a_mirror() {
        // Regression: a real disabled folder literally named with
        // the mirror marker prefix must not be classified as a
        // mirror copy of the enabled skill it mentions: warm verify
        // stays fresh (no rebuild churn).
        let base = temp_dir("markerdisabled");
        let folder = base.join("skills");
        let disabled = folder.join("\u{1}mirror:foo");
        std::fs::create_dir_all(&disabled).expect("dir");
        std::fs::write(
            disabled.join("SKILL.md.disabled"),
            good("foo", "Disabled foo", "B"),
        )
        .expect("disabled doc");
        write_skill(&folder, "bar", &good("foo", "Enabled foo", "B"));
        let folders = [folder];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["foo"]);
        let picker = base.join("picker");
        assert!(save_index(&picker, "codex", &outcome.bytes, None));
        let loaded = load_saved(&picker, "codex").expect("load");
        for _ in 0..2 {
            let enumerated = enumerated(&folders, "codex");
            assert!(
                verify_current_within(&loaded, &enumerated, None).is_some(),
                "ordinary marker-named disabled folder must verify fresh"
            );
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn ordinary_marker_named_skipped_folder_not_a_mirror() {
        // Same regression for an ordinary skipped (unbuildable)
        // folder whose name carries the mirror marker prefix.
        let base = temp_dir("markerskipped");
        let folder = base.join("skills");
        write_skill(
            &folder,
            "\u{1}mirror:foo",
            "---\nname: foo\ndescription: Disabled by flag\n---\nbody\n",
        );
        // Make it skipped via disable-model-invocation frontmatter:
        // rewrite with the flag set.
        std::fs::write(
            folder.join("\u{1}mirror:foo").join("SKILL.md"),
            "---\nname: foo\ndescription: Disabled by flag\ndisable-model-invocation: true\n---\nbody\n",
        )
        .expect("rewrite");
        write_skill(&folder, "bar", &good("foo", "Enabled foo", "B"));
        let folders = [folder];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["foo"]);
        let picker = base.join("picker");
        assert!(save_index(&picker, "codex", &outcome.bytes, None));
        let loaded = load_saved(&picker, "codex").expect("load");
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current_within(&loaded, &enumerated, None).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn save_reserve_banks_partial_before_deadline() {
        // Item 2: with the save deadline already exhausted, the
        // build must stop immediately (nothing fits the reserve)
        // and still return a valid incomplete outcome that the
        // caller can save — progress is never lost to a watchdog
        // kill mid-save. The reserve itself is sized conservatively.
        assert!(
            save_reserve_for(64 * 1024 * 1024, 32.0 * 1024.0 * 1024.0)
                >= std::time::Duration::from_secs(2)
        );
        assert_eq!(
            save_reserve_for(0, SAVE_THROUGHPUT_DEFAULT_BPS),
            std::time::Duration::from_millis(SAVE_MARGIN_MS)
        );
        // Throughput estimate: untimed reads fall back to the
        // default; timed reads are clamped to the sane band.
        assert_eq!(
            measured_throughput(0, std::time::Duration::ZERO),
            SAVE_THROUGHPUT_DEFAULT_BPS
        );
        assert_eq!(
            measured_throughput(2 * 1024 * 1024, std::time::Duration::from_secs(10)),
            SAVE_THROUGHPUT_MIN_BPS
        );
        let base = temp_dir("savereserve");
        let folder = base.join("skills");
        write_skill(&folder, "alpha", &good("alpha", "Alpha topic", "B"));
        write_skill(&folder, "beta", &good("beta", "Beta topic", "B"));
        let enumerated = enumerated(std::slice::from_ref(&folder), "codex");
        let outcome = build_partial_enumerated(
            &enumerated,
            "codex",
            true,
            None,
            Some(crate::Deadline::after(std::time::Duration::ZERO)),
            None,
        )
        .expect("partial outcome");
        assert!(!outcome.complete);
        assert_eq!(outcome.index.entry_count(), 0);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn same_folder_name_in_two_roots_both_survive() {
        // Item 4 repro A: the same folder name in two Codex roots
        // with different identities must not hide the second skill.
        let base = temp_dir("duproot");
        let first = base.join("agents-skills");
        let second = base.join("codex-skills");
        write_skill(
            &first,
            "shared-folder",
            &good("alpha-skill", "Alpha skill", "B"),
        );
        write_skill(
            &second,
            "shared-folder",
            &good("beta-skill", "Beta skill", "B"),
        );
        let folders = [first, second];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(
            enabled_names(&outcome.index),
            vec!["alpha-skill", "beta-skill"]
        );
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current(&outcome.index, &enumerated).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn same_folder_and_identity_in_two_roots_is_excluded() {
        // Item 4 repro B: same folder name AND same identity in two
        // roots takes the duplicate-identity rule (excluded), not
        // first-root-wins.
        let base = temp_dir("duprootident");
        let first = base.join("agents-skills");
        let second = base.join("codex-skills");
        write_skill(
            &first,
            "shared-folder",
            &good("alpha-skill", "Alpha one", "B"),
        );
        write_skill(
            &second,
            "shared-folder",
            &good("alpha-skill", "Alpha two", "B"),
        );
        write_skill(&second, "beta", &good("beta", "Beta topic", "B"));
        let folders = [first, second];
        let outcome = build_partial(&folders, "codex", None, None, None, None).expect("build");
        assert!(outcome.complete);
        assert_eq!(enabled_names(&outcome.index), vec!["beta"]);
        let enumerated = enumerated(&folders, "codex");
        assert!(verify_current(&outcome.index, &enumerated).is_some());
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn edits_new_skills_and_removals_are_detected() {
        let base = temp_dir("fresh");
        let folder = base.join("skills");
        let doc = write_skill(&folder, "alpha", &good("alpha", "First", "body"));
        let (index, _) = build_index(std::slice::from_ref(&folder), "codex", None).expect("build");
        assert!(
            verify_current(&index, &enumerated(std::slice::from_ref(&folder), "codex")).is_some()
        );
        std::fs::write(&doc, good("alpha", "First but longer text", "body")).expect("edit");
        assert!(
            verify_current(&index, &enumerated(std::slice::from_ref(&folder), "codex")).is_none()
        );
        let (index2, _) =
            build_index(std::slice::from_ref(&folder), "codex", None).expect("rebuild");
        assert!(
            verify_current(&index2, &enumerated(std::slice::from_ref(&folder), "codex")).is_some()
        );
        // Adding a folder is noticed (by enumeration), removing is too.
        write_skill(&folder, "beta", &good("beta", "Second", "body"));
        assert!(
            verify_current(&index2, &enumerated(std::slice::from_ref(&folder), "codex")).is_none()
        );
        std::fs::remove_dir_all(folder.join("alpha")).expect("remove alpha");
        assert!(
            verify_current(&index2, &enumerated(std::slice::from_ref(&folder), "codex")).is_none()
        );
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn disable_then_enable_by_rename_is_detected() {
        let base = temp_dir("renamecycle");
        let folder = base.join("skills");
        let doc = write_skill(&folder, "alpha", &good("alpha", "First", "body"));
        let disabled = folder.join("alpha").join("SKILL.md.disabled");
        let (index, _) = build_index(std::slice::from_ref(&folder), "codex", None).expect("build");
        assert_eq!(enabled_names(&index), vec!["alpha"]);
        std::fs::rename(&doc, &disabled).expect("disable rename");
        assert!(
            verify_current(&index, &enumerated(std::slice::from_ref(&folder), "codex")).is_none()
        );
        let (index2, _) =
            build_index(std::slice::from_ref(&folder), "codex", None).expect("rebuild disabled");
        assert_eq!(enabled_names(&index2), Vec::<&str>::new());
        assert!(
            verify_current(&index2, &enumerated(std::slice::from_ref(&folder), "codex")).is_some()
        );
        std::fs::rename(&disabled, &doc).expect("enable rename");
        assert!(
            verify_current(&index2, &enumerated(std::slice::from_ref(&folder), "codex")).is_none()
        );
        let (index3, _) =
            build_index(std::slice::from_ref(&folder), "codex", None).expect("rebuild enabled");
        assert_eq!(enabled_names(&index3), vec!["alpha"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn partial_build_resumes_from_cache() {
        let base = temp_dir("partial");
        let folder = base.join("skills");
        write_skill(
            &folder,
            "alpha",
            &good("alpha", "First alpha topic", "body"),
        );
        write_skill(&folder, "beta", &good("beta", "Second beta topic", "body"));
        write_skill(
            &folder,
            "gamma",
            &good("gamma", "Third gamma topic", "body"),
        );
        let past = Deadline::after(std::time::Duration::ZERO);
        let first = build_partial(
            std::slice::from_ref(&folder),
            "codex",
            None,
            Some(past),
            None,
            None,
        )
        .expect("partial outcome");
        assert!(!first.complete);
        assert_eq!(first.index.built_entry_count(), 0);
        assert!(!first.index.complete());
        let picker = base.join("picker-partial");
        assert!(save_index(&picker, "codex", &first.bytes, None));
        let (ok, partial_info) = self_check_index(&picker, "codex");
        assert!(!ok);
        assert_eq!(partial_info.built_skills, Some(0));
        let done = build_partial(
            std::slice::from_ref(&folder),
            "codex",
            None,
            None,
            None,
            Some(&first.index),
        )
        .expect("completed outcome");
        assert!(done.complete);
        assert_eq!(done.index.built_entry_count(), 3);
        assert!(done.index.complete());
        // Edit one skill: with an expired entry deadline the other two
        // entries come from cache and only the edited one is missing.
        let doc = folder.join("beta").join("SKILL.md");
        std::fs::write(&doc, good("beta", "Second beta topic revised", "body")).expect("edit");
        let partial = build_partial(
            std::slice::from_ref(&folder),
            "codex",
            None,
            Some(past),
            None,
            Some(&done.index),
        )
        .expect("partial after edit");
        assert!(!partial.complete);
        assert_eq!(partial.index.built_entry_count(), 2);
        let redone = build_partial(
            std::slice::from_ref(&folder),
            "codex",
            None,
            None,
            None,
            Some(&partial.index),
        )
        .expect("redone");
        assert!(redone.complete);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn expired_deadline_aborts_build_and_save_without_half_writing() {
        let base = temp_dir("deadline");
        let folder = base.join("skills");
        write_skill(&folder, "alpha", &good("alpha", "First", "body"));
        let past = Deadline::after(std::time::Duration::ZERO);
        assert!(past.expired());
        assert!(build_index(std::slice::from_ref(&folder), "codex", Some(past)).is_none());
        let picker = base.join("picker");
        assert!(!save_index(&picker, "codex", b"bytes", Some(past)));
        assert!(!index_path(&picker, "codex").exists());
        let leftovers: Vec<PathBuf> = std::fs::read_dir(picker.join("index"))
            .expect("index dir")
            .filter_map(Result::ok)
            .map(|e| e.path())
            .collect();
        assert!(leftovers.is_empty(), "leftovers: {leftovers:?}");
        let (_, bytes) = build_index(std::slice::from_ref(&folder), "codex", None).expect("build");
        assert!(save_index(&picker, "codex", &bytes, None));
        assert!(!save_index(&picker, "codex", b"garbage", Some(past)));
        let loaded = load_saved(&picker, "codex").expect("still valid");
        assert_eq!(loaded.entry_count(), 1);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn index_info_reports_without_building() {
        let base = temp_dir("indexinfo");
        let folder = base.join("skills");
        let doc = write_skill(&folder, "alpha", &good("alpha", "First", "body"));
        let picker = base.join("picker");
        let missing = index_info_for(&picker, "codex", std::slice::from_ref(&folder));
        assert_eq!(
            missing,
            IndexInfo {
                exists: false,
                format_version: None,
                skills: None,
                built_skills: None,
                total_skills: None,
                built_at: None,
                fresh: None,
                problem: Some("building"),
                skill_limit: SKILL_LIMIT,
            }
        );
        assert!(!picker.exists());
        let (_, bytes) = build_index(std::slice::from_ref(&folder), "codex", None).expect("build");
        assert!(save_index(&picker, "codex", &bytes, None));
        let info = index_info_for(&picker, "codex", std::slice::from_ref(&folder));
        assert!(info.exists);
        assert_eq!(info.format_version, Some(crate::index::FORMAT_VERSION));
        assert_eq!(info.skills, Some(1));
        assert_eq!(info.built_skills, Some(1));
        assert_eq!(info.total_skills, Some(1));
        assert!(info.built_at.is_some_and(|t| t > 0));
        assert_eq!(info.fresh, Some(true));
        // Item 12: totalSkills is the current catalogue count from
        // enumeration, so a newly added skill shows built < total
        // even though the stored index has not been rebuilt yet.
        write_skill(&folder, "beta", &good("beta", "Second", "body"));
        let grown = index_info_for(&picker, "codex", std::slice::from_ref(&folder));
        assert_eq!(grown.skills, Some(1));
        assert_eq!(grown.built_skills, Some(1));
        assert_eq!(grown.total_skills, Some(2));
        assert_eq!(grown.fresh, Some(false));
        let (ok, _) = self_check_index(&picker, "codex");
        assert!(ok);
        std::fs::write(&doc, good("alpha", "First but longer", "body")).expect("edit");
        let stale = index_info_for(&picker, "codex", std::slice::from_ref(&folder));
        assert_eq!(stale.fresh, Some(false));
        assert_eq!(stale.skills, Some(1));
        std::fs::write(index_path(&picker, "codex"), b"garbage").expect("corrupt");
        let corrupt = index_info_for(&picker, "codex", std::slice::from_ref(&folder));
        assert!(corrupt.exists);
        assert_eq!(corrupt.format_version, None);
        assert_eq!(corrupt.skills, None);
        assert_eq!(corrupt.fresh, None);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn save_failure_keeps_old_index_intact() {
        // Bounded storage-failure fixture (item 1): with the index
        // directory read-only, a save fails cleanly (false, no temp
        // litter) and the previous index bytes are untouched; once
        // writable again, saving recovers immediately.
        use std::os::unix::fs::PermissionsExt;
        let base = temp_dir("savefail");
        let folder = base.join("skills");
        write_skill(&folder, "alpha", &good("alpha", "First", "body"));
        let picker = base.join("picker");
        let (_index, bytes) =
            build_index(std::slice::from_ref(&folder), "codex", None).expect("build");
        assert!(save_index(&picker, "codex", &bytes, None));
        let index_dir = picker.join("index");
        let target = index_path(&picker, "codex");
        let before = std::fs::read(&target).expect("old index");
        std::fs::set_permissions(&index_dir, std::fs::Permissions::from_mode(0o500)).expect("ro");
        let saved = save_index(
            &picker,
            "codex",
            b"replacement bytes that must not land",
            None,
        );
        std::fs::set_permissions(&index_dir, std::fs::Permissions::from_mode(0o700)).expect("rw");
        assert!(!saved);
        assert_eq!(std::fs::read(&target).expect("old index after"), before);
        let tmps: Vec<_> = std::fs::read_dir(&index_dir)
            .expect("list")
            .filter_map(Result::ok)
            .filter(|e| e.file_name().to_string_lossy().starts_with(".tmp-"))
            .collect();
        assert_eq!(tmps.len(), 0, "failed save leaves no temp file");
        assert!(
            save_index(&picker, "codex", &bytes, None),
            "writable again: save recovers"
        );
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn save_and_load_round_trip() {
        let base = temp_dir("save");
        let folder = base.join("skills");
        write_skill(&folder, "alpha", &good("alpha", "First", "body"));
        let picker = base.join("picker");
        let (_, bytes) = build_index(std::slice::from_ref(&folder), "codex", None).expect("build");
        assert!(save_index(&picker, "codex", &bytes, None));
        let loaded = load_saved(&picker, "codex").expect("load");
        assert_eq!(loaded.entry_count(), 1);
        assert!(
            verify_current(&loaded, &enumerated(std::slice::from_ref(&folder), "codex")).is_some()
        );
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let mode = std::fs::metadata(index_path(&picker, "codex"))
                .expect("meta")
                .permissions()
                .mode();
            assert_eq!(mode & 0o777, 0o600);
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn symlinked_document_escaping_folder_is_skipped() {
        let base = temp_dir("linkescape");
        let folder = base.join("skills");
        let outside = write_skill(
            &base.join("outside"),
            "secret",
            &good("secret", "Outside", "B"),
        );
        let dir = folder.join("secret");
        std::fs::create_dir_all(&dir).expect("dir");
        std::os::unix::fs::symlink(&outside, dir.join("SKILL.md")).expect("link out");
        let inside_dir = folder.join("linked-in");
        std::fs::create_dir_all(&inside_dir).expect("dir");
        std::fs::write(
            inside_dir.join("real.md"),
            good("linked-in", "Inside link", "B"),
        )
        .expect("real");
        std::os::unix::fs::symlink(inside_dir.join("real.md"), inside_dir.join("SKILL.md"))
            .expect("link in");
        let (index, _) =
            build_index(std::slice::from_ref(&folder), "claude-code", None).expect("build");
        assert_eq!(enabled_names(&index), vec!["linked-in"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn symlinked_skill_folder_is_enumerated_and_built() {
        // enumerate() uses the readdir file type when known; a
        // symlinked folder must still count (is_dir() follows it).
        let base = temp_dir("linkfolder");
        let folder = base.join("skills");
        let real = base.join("real").join("linked-skill");
        std::fs::create_dir_all(&real).expect("real dir");
        std::fs::write(
            real.join("SKILL.md"),
            good("linked-skill", "Linked folder skill", "body"),
        )
        .expect("write");
        std::fs::create_dir_all(&folder).expect("folder");
        std::os::unix::fs::symlink(&real, folder.join("linked-skill")).expect("link folder");
        let (index, _) =
            build_index(std::slice::from_ref(&folder), "claude-code", None).expect("build");
        assert_eq!(enabled_names(&index), vec!["linked-skill"]);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn fifo_document_is_skipped_without_hanging() {
        let base = temp_dir("fifo");
        let folder = base.join("skills");
        let dir = folder.join("fifo-skill");
        std::fs::create_dir_all(&dir).expect("dir");
        let status = std::process::Command::new("mkfifo")
            .arg(dir.join("SKILL.md"))
            .status()
            .expect("mkfifo");
        assert!(status.success());
        write_skill(&folder, "real-one", &good("real-one", "Real", "B"));
        let (index, _) =
            build_index(std::slice::from_ref(&folder), "claude-code", None).expect("build");
        assert_eq!(enabled_names(&index), vec!["real-one"]);
        let _ = std::fs::remove_dir_all(&base);
    }
}
