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
    EntrySource, FileStamp, Hash64, IncrementalEntry, IndexFile, KIND_DISABLED, KIND_ENABLED,
    KIND_MIRROR, KIND_SKIPPED, MAX_ENTRIES, MAX_PAYLOAD, build_file_and_index_incremental,
    build_file_and_index_incremental_with_save_deadline, stamp_from, stamp_of, valid_skill_name,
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

/// Minimum sorted folder entries before the freshness stat scan is
/// fanned out across worker threads. Small libraries stay sequential so
/// the thread spawn cost is never paid for a handful of stats.
const STAT_PARALLEL_MIN_FOLDERS: usize = 256;
/// Maximum worker threads for the parallel freshness stat scan
/// (`available_parallelism` caps this further).
const STAT_MAX_WORKERS: usize = 4;

/// Facts the freshness scan collects for one directory entry before the
/// sequential claim/deadline pass decides whether it becomes a skill.
struct FolderFacts {
    is_dir: bool,
    doc_path: PathBuf,
    doc_stamp: Option<FileStamp>,
    doc_is_file: bool,
    disabled_stamp: Option<FileStamp>,
    aux_stamp: FileStamp,
}

fn stat_folder(dir_path: &Path, known_is_dir: Option<bool>, agent: &str) -> FolderFacts {
    let is_dir = known_is_dir.unwrap_or_else(|| dir_path.is_dir());
    if !is_dir {
        return FolderFacts {
            is_dir: false,
            doc_path: PathBuf::new(),
            doc_stamp: None,
            doc_is_file: false,
            disabled_stamp: None,
            aux_stamp: FileStamp::ZERO,
        };
    }
    let doc_path = dir_path.join("SKILL.md");
    let (doc_stamp, doc_is_file) = meta_stamp(&doc_path);
    // The disabled file only matters when SKILL.md is absent (renaming
    // SKILL.md to SKILL.md.disabled surfaces then); statting it for
    // every enabled skill would double the per-prompt stat count for no
    // decision difference.
    let disabled_stamp = if doc_stamp.is_none() {
        stamp_of(&dir_path.join("SKILL.md.disabled"))
    } else {
        None
    };
    let aux_stamp = if agent == "codex" && (doc_stamp.is_some() || disabled_stamp.is_some()) {
        settings::openai_stamp(dir_path).unwrap_or(FileStamp::ZERO)
    } else {
        FileStamp::ZERO
    };
    FolderFacts {
        is_dir: true,
        doc_path,
        doc_stamp,
        doc_is_file,
        disabled_stamp,
        aux_stamp,
    }
}

/// Prefetches folder facts on up to `workers` scoped threads. Each worker
/// checks the deadline before each folder and leaves the remaining slots
/// empty on expiry; returning `None` means spawning failed and the caller
/// must use the sequential pass.
fn stat_folders_parallel(
    collected: &[(usize, String, PathBuf, Option<bool>)],
    agent: &str,
    deadline: Option<Deadline>,
    workers: usize,
) -> Option<Vec<Option<FolderFacts>>> {
    if collected.len() < 2 || workers < 2 {
        return None;
    }
    let chunk_size = collected.len().div_ceil(workers).max(1);
    let mut facts: Vec<Option<FolderFacts>> = Vec::with_capacity(collected.len());
    facts.resize_with(collected.len(), || None);
    let spawned = std::thread::scope(|scope| {
        for (chunk_index, (items, slots)) in collected
            .chunks(chunk_size)
            .zip(facts.chunks_mut(chunk_size))
            .enumerate()
        {
            let result = std::thread::Builder::new()
                .name(format!("sneck-pick-stat-{chunk_index}"))
                .spawn_scoped(scope, move || {
                    for (item, slot) in items.iter().zip(slots.iter_mut()) {
                        if deadline.is_some_and(|d| d.expired()) {
                            break;
                        }
                        let (_, _, dir_path, known_is_dir) = item;
                        *slot = Some(stat_folder(dir_path, *known_is_dir, agent));
                    }
                });
            if result.is_err() {
                return false;
            }
        }
        true
    });
    spawned.then_some(facts)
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
    enumerate_with_workers(folders, agent, deadline, None)
}

/// Shared implementation of [`enumerate`]. `forced_workers` is only used
/// by unit tests to compare the prefetch and sequential paths on small
/// trees; production passes `None` and respects
/// [`STAT_PARALLEL_MIN_FOLDERS`] / [`STAT_MAX_WORKERS`].
fn enumerate_with_workers(
    folders: &[PathBuf],
    agent: &str,
    deadline: Option<Deadline>,
    forced_workers: Option<usize>,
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
    let workers = match forced_workers {
        Some(n) => n,
        None if collected.len() >= STAT_PARALLEL_MIN_FOLDERS => {
            std::thread::available_parallelism()
                .map_or(1, std::num::NonZeroUsize::get)
                .min(STAT_MAX_WORKERS)
        }
        None => 1,
    };
    let prefetched = if workers >= 2 {
        stat_folders_parallel(&collected, agent, deadline, workers)
    } else {
        None
    };
    Some(finish_enumerate(collected, prefetched, agent, deadline))
}

/// The sequential claim, deadline and over-limit pass over collected
/// folders, consuming prefetched facts when present or stat-ing each
/// folder on the calling thread otherwise.
fn finish_enumerate(
    collected: Vec<(usize, String, PathBuf, Option<bool>)>,
    mut prefetched: Option<Vec<Option<FolderFacts>>>,
    agent: &str,
    deadline: Option<Deadline>,
) -> (Vec<EnumeratedSkill>, bool, bool) {
    // Claims are root-qualified: the same folder name in two roots
    // (e.g. `.agents/skills/x` and `.codex/skills/x`) is two folders
    // and both survive enumeration (item 4); the duplicate-identity
    // rule in the builder decides what that means for suggestions.
    let mut claimed = HashSet::new();
    let mut complete = true;
    let mut over_limit = false;
    let mut out: Vec<EnumeratedSkill> = Vec::with_capacity(collected.len());
    for (pos, (root_index, name, dir_path, known_is_dir)) in collected.into_iter().enumerate() {
        if deadline.is_some_and(|d| d.expired()) {
            complete = false;
            break;
        }
        let facts = if let Some(slots) = prefetched.as_mut() {
            // A missing prefetched slot means the worker stopped at the
            // deadline: behave exactly like a deadline hit in this loop.
            match slots[pos].take() {
                Some(facts) => facts,
                None => {
                    complete = false;
                    break;
                }
            }
        } else {
            stat_folder(&dir_path, known_is_dir, agent)
        };
        if !facts.is_dir {
            continue;
        }
        let doc_path = facts.doc_path;
        let doc_stamp = facts.doc_stamp;
        let doc_is_file = facts.doc_is_file;
        let disabled_stamp = facts.disabled_stamp;
        // Claim the (root, folder name) only now that the folder
        // yielded a document (or a disabled document); earlier
        // roots' empty folders and plain files never claim.
        if doc_stamp.is_none() && disabled_stamp.is_none() {
            continue;
        }
        if !claimed.insert((root_index, name.clone())) {
            continue;
        }
        let aux_stamp = facts.aux_stamp;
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
    (out, complete, over_limit)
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

#[derive(Clone)]
enum OwnedPayload {
    V2(Vec<u8>),
    Parts {
        parts: Box<crate::semantic::SkillParts>,
        canonical_len: usize,
    },
    ReusedCompact {
        prev_index: usize,
        canonical_len: usize,
        compact_len: usize,
        row_term_count: usize,
    },
}

impl OwnedPayload {
    fn canonical_len(&self) -> usize {
        match self {
            OwnedPayload::V2(bytes) => bytes.len(),
            OwnedPayload::Parts { canonical_len, .. } => *canonical_len,
            OwnedPayload::ReusedCompact { canonical_len, .. } => *canonical_len,
        }
    }
}

#[derive(Clone)]
struct OwnedEntry {
    name: String,
    dir_name: String,
    kind: u8,
    stamp: FileStamp,
    aux_stamp: FileStamp,
    content_hash: u64,
    payload: OwnedPayload,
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
        payload: OwnedPayload::V2(Vec::new()),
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
    let entry = crate::semantic::build_skill_parts(model, &identity, description, &parsed.body);
    match entry {
        Ok(parts) => {
            let Some(canonical_len) = parts.canonical_len() else {
                return Some(skipped(identity));
            };
            if canonical_len > MAX_PAYLOAD {
                return Some(skipped(identity));
            }
            Some(OwnedEntry {
                name: identity,
                dir_name: enumerated.dir_name.clone(),
                kind: KIND_ENABLED,
                stamp,
                aux_stamp: enumerated.aux_stamp,
                content_hash: streamed.hash,
                payload: OwnedPayload::Parts {
                    parts: Box::new(parts),
                    canonical_len,
                },
                enum_index,
                root_index: enumerated.root_index,
            })
        }
        _ => Some(skipped(identity)),
    }
}

fn build_dirty_enabled_entry(
    item: &EnumeratedSkill,
    agent: &str,
    model: &crate::semantic::Model<'_>,
    enum_index: usize,
    present_stamp: FileStamp,
    prefetched: Option<StreamedRead>,
    deadline: Option<Deadline>,
) -> (Option<OwnedEntry>, u64) {
    let skipped = || kind2_entry(item.dir_name.clone(), item, present_stamp, 0, enum_index);
    if item.doc_is_file && symlink_escapes(&item.dir_path, &item.doc_path) {
        return (Some(skipped()), 0);
    }
    let (streamed, bytes_read) = if let Some(streamed) = prefetched {
        (streamed, 0)
    } else {
        if !item.doc_is_file {
            return (Some(skipped()), 0);
        }
        match read_streaming(&item.doc_path, deadline, MAX_SKILL_BYTES) {
            Ok(streamed) => {
                let len = streamed.total_len;
                (streamed, len)
            }
            // An unreadable entry must not keep the whole index incomplete.
            Err(StreamFail::Permanent) => return (Some(skipped()), 0),
            Err(StreamFail::Deadline) => return (None, 0),
        }
    };
    let Some(owned) = build_enabled_entry(item, agent, model, &streamed, enum_index) else {
        return (None, bytes_read);
    };
    if stamp_of(&item.doc_path) != Some(present_stamp) {
        return (None, bytes_read);
    }
    (Some(owned), bytes_read)
}

/// Precompute independent entries only for a cold build without a deadline.
/// Each worker writes a disjoint slice; the caller still assembles the index
/// in enumeration order. If a worker cannot start, use the sequential path.
fn parallel_cold_entries(
    enumerated: &[EnumeratedSkill],
    agent: &str,
    model: &crate::semantic::Model<'_>,
) -> Option<Vec<Option<OwnedEntry>>> {
    const MIN_ENABLED: usize = 8;
    const MAX_WORKERS: usize = 4;
    let workers = std::thread::available_parallelism()
        .map_or(1, std::num::NonZeroUsize::get)
        .min(MAX_WORKERS);
    let enabled = enumerated
        .iter()
        .filter(|item| item.doc_stamp.is_some())
        .take(MIN_ENABLED)
        .count();
    if workers < 2 || enabled < MIN_ENABLED {
        return None;
    }
    let chunk_size = enumerated.len().div_ceil(workers);
    let mut entries = Vec::with_capacity(enumerated.len());
    entries.resize_with(enumerated.len(), || None);
    let spawned = std::thread::scope(|scope| {
        for (chunk, (skills, slots)) in enumerated
            .chunks(chunk_size)
            .zip(entries.chunks_mut(chunk_size))
            .enumerate()
        {
            let result = std::thread::Builder::new().spawn_scoped(scope, move || {
                for (offset, (item, slot)) in skills.iter().zip(slots).enumerate() {
                    if let Some(stamp) = item.doc_stamp {
                        *slot = build_dirty_enabled_entry(
                            item,
                            agent,
                            model,
                            chunk * chunk_size + offset,
                            stamp,
                            None,
                            None,
                        )
                        .0;
                    }
                }
            });
            if result.is_err() {
                return false;
            }
        }
        true
    });
    spawned.then_some(entries)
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

/// Assumed writer encoding throughput (bytes/second) when reserving
/// time for the writer before the save deadline. No fixed margin is
/// added: the save reserve already carries [`SAVE_MARGIN_MS`], and a
/// writer that overruns this sub-deadline banks its encoded prefix.
const WRITER_THROUGHPUT_DEFAULT_BPS: f64 = 96.0 * 1024.0 * 1024.0;

#[must_use]
#[allow(clippy::cast_precision_loss)]
fn writer_reserve_for(bytes: usize) -> std::time::Duration {
    std::time::Duration::from_secs_f64(bytes as f64 / WRITER_THROUGHPUT_DEFAULT_BPS)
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

/// Throughput estimate for the current pass, including the nominal
/// load time of the previous index as a prior.
#[allow(clippy::cast_precision_loss)]
fn pass_throughput(read_bytes: u64, elapsed: std::time::Duration, prior_bytes: u64) -> f64 {
    measured_throughput(
        read_bytes,
        elapsed
            + std::time::Duration::from_secs_f64(prior_bytes as f64 / SAVE_THROUGHPUT_DEFAULT_BPS),
    )
}

/// Incremental save-size upper-bound tracker for the save reserve.
/// Counts metadata, exact reused row bytes, upper-bound new-term
/// record bytes deduplicated from freshly built payload term lists,
/// previous dictionary-record bytes copied by an incremental save,
/// and the full old+new permutation, using wide IDs unless a <=65,536
/// distinct-term bound is proven.
struct SaveEstimate<'a> {
    previous: Option<&'a IndexFile>,
    meta_bytes: usize,
    reused_row_bytes: usize,
    reused_row_term_count: usize,
    v2_fixed_row_bytes: usize,
    v2_term_occurrences: usize,
    v2_terms: std::collections::HashSet<Box<[u8]>>,
    v2_term_record_bytes: usize,
}

impl<'a> SaveEstimate<'a> {
    fn new(previous: Option<&'a IndexFile>) -> SaveEstimate<'a> {
        SaveEstimate {
            previous,
            meta_bytes: 0,
            reused_row_bytes: 0,
            reused_row_term_count: 0,
            v2_fixed_row_bytes: 0,
            v2_term_occurrences: 0,
            v2_terms: std::collections::HashSet::new(),
            v2_term_record_bytes: 0,
        }
    }

    fn add_term(&mut self, raw: &[u8]) {
        if self.v2_terms.contains(raw) {
            return;
        }
        if self.v2_terms.insert(raw.to_vec().into_boxed_slice()) {
            self.v2_term_record_bytes = self
                .v2_term_record_bytes
                .saturating_add(4)
                .saturating_add(raw.len());
        }
    }

    fn add_v2_payload(&mut self, payload: &[u8]) {
        let Some(header) = payload.get(..8) else {
            self.v2_term_record_bytes = self.v2_term_record_bytes.saturating_add(payload.len());
            return;
        };
        let count = usize::try_from(u32::from_le_bytes([
            header[4], header[5], header[6], header[7],
        ]))
        .unwrap_or(usize::MAX);
        let mut pos = 8usize;
        for _ in 0..count {
            let Some(len_start) = pos.checked_add(4) else {
                self.v2_term_record_bytes = self.v2_term_record_bytes.saturating_add(payload.len());
                return;
            };
            let Some(len_raw) = payload.get(pos..len_start) else {
                self.v2_term_record_bytes = self.v2_term_record_bytes.saturating_add(payload.len());
                return;
            };
            let len = usize::try_from(u32::from_le_bytes([
                len_raw[0], len_raw[1], len_raw[2], len_raw[3],
            ]))
            .unwrap_or(usize::MAX);
            let Some(end) = len_start.checked_add(len) else {
                self.v2_term_record_bytes = self.v2_term_record_bytes.saturating_add(payload.len());
                return;
            };
            let Some(term) = payload.get(len_start..end) else {
                self.v2_term_record_bytes = self.v2_term_record_bytes.saturating_add(payload.len());
                return;
            };
            self.add_term(term);
            let Some(next) = end.checked_add(6) else {
                self.v2_term_record_bytes = self.v2_term_record_bytes.saturating_add(payload.len());
                return;
            };
            pos = next;
        }
    }

    fn add(&mut self, entry: &OwnedEntry) -> bool {
        self.meta_bytes = self
            .meta_bytes
            .saturating_add(113)
            .saturating_add(entry.name.len())
            .saturating_add(entry.dir_name.len());
        match &entry.payload {
            OwnedPayload::V2(payload) if entry.kind == KIND_ENABLED => {
                if let Some(header) = payload.get(..8) {
                    let dim = usize::try_from(u32::from_le_bytes([
                        header[0], header[1], header[2], header[3],
                    ]))
                    .unwrap_or(usize::MAX);
                    let count = usize::try_from(u32::from_le_bytes([
                        header[4], header[5], header[6], header[7],
                    ]))
                    .unwrap_or(usize::MAX);
                    self.v2_fixed_row_bytes = self
                        .v2_fixed_row_bytes
                        .saturating_add(12)
                        .saturating_add(dim)
                        .saturating_add(count.saturating_mul(6));
                    self.v2_term_occurrences = self.v2_term_occurrences.saturating_add(count);
                } else {
                    self.v2_term_record_bytes =
                        self.v2_term_record_bytes.saturating_add(payload.len());
                }
                self.add_v2_payload(payload);
            }
            OwnedPayload::V2(_) => {}
            OwnedPayload::Parts { parts, .. } if entry.kind == KIND_ENABLED => {
                self.v2_fixed_row_bytes = self
                    .v2_fixed_row_bytes
                    .saturating_add(12)
                    .saturating_add(parts.dim)
                    .saturating_add(parts.term_count().saturating_mul(6));
                self.v2_term_occurrences =
                    self.v2_term_occurrences.saturating_add(parts.term_count());
                for term in parts.iter_terms() {
                    let Some((term, _)) = term else {
                        return false;
                    };
                    self.add_term(term);
                }
            }
            OwnedPayload::Parts { .. } => {}
            OwnedPayload::ReusedCompact {
                compact_len,
                row_term_count,
                ..
            } => {
                self.reused_row_bytes = self.reused_row_bytes.saturating_add(*compact_len);
                self.reused_row_term_count =
                    self.reused_row_term_count.saturating_add(*row_term_count);
            }
        }
        true
    }

    fn finish(&self) -> usize {
        let base_compact = self.previous.filter(|p| p.is_compact());
        let base_terms = base_compact.map_or(0, IndexFile::dictionary_term_count);
        let base_width = base_compact.map_or(0, IndexFile::term_id_width);
        let base_dict_bytes = base_compact.map_or(0, IndexFile::dictionary_records_len);
        let new_terms = self.v2_terms.len();
        let distinct_upper = base_terms.saturating_add(new_terms);
        // Wide IDs unless <=65,536 distinct terms is proven: an
        // existing wide dictionary stays wide; a narrow dictionary
        // stays narrow only when old + new distinct terms fit.
        let width = if base_width == crate::index::TERM_ID_WIDTH_WIDE || distinct_upper > 65_536 {
            crate::index::TERM_ID_WIDTH_WIDE
        } else {
            crate::index::TERM_ID_WIDTH_NARROW
        };
        // A width switch re-encodes reused rows widened.
        let reused_wide_adjust = if width > base_width {
            self.reused_row_term_count
                .saturating_mul(width.saturating_sub(base_width))
        } else {
            0
        };
        let rows = self
            .reused_row_bytes
            .saturating_add(reused_wide_adjust)
            .saturating_add(self.v2_fixed_row_bytes)
            .saturating_add(self.v2_term_occurrences.saturating_mul(width));
        let perm_bytes = distinct_upper.saturating_mul(width);
        let dict_bytes = base_dict_bytes.saturating_add(self.v2_term_record_bytes);
        crate::index::HEADER_LEN
            .saturating_add(8)
            .saturating_add(crate::index::DICT_PREFIX_LEN)
            .saturating_add(self.meta_bytes)
            .saturating_add(rows)
            .saturating_add(dict_bytes)
            .saturating_add(perm_bytes)
            .min(crate::index::MAX_INDEX_BYTES)
    }
}

#[cfg(test)]
fn estimated_bytes(assembled: &[OwnedEntry], previous: Option<&IndexFile>) -> usize {
    let mut estimate = SaveEstimate::new(previous);
    for entry in assembled {
        if !estimate.add(entry) {
            return usize::MAX;
        }
    }
    estimate.finish()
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
            .checked_add(entry.payload.canonical_len())?;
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
    let full_rebuild = soft_deadline.is_none() && save_deadline.is_none();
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
    let mut reserve_estimate = SaveEstimate::new(previous);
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
    let mut cold_entries =
        if soft_deadline.is_none() && save_deadline.is_none() && previous.is_none() {
            parallel_cold_entries(enumerated, agent, model)
        } else {
            None
        };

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
                find_unused(
                    candidates,
                    |i| used_prev.contains(&i),
                    |e| {
                        e.stamp == present_stamp
                            && e.aux_stamp == item.aux_stamp
                            && e.kind == present_kind
                    },
                )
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
                && let Some(payload) =
                    if prev.is_compact() && !full_rebuild && prev_entry.kind == KIND_ENABLED {
                        prev.decoded_payload_len(prev_idx)
                            .and_then(|canonical_len| {
                                prev.stored_payload_len(prev_idx).and_then(|compact_len| {
                                    prev.stored_row_term_count(prev_idx).map(|row_term_count| {
                                        OwnedPayload::ReusedCompact {
                                            prev_index: prev_idx,
                                            canonical_len,
                                            compact_len,
                                            row_term_count,
                                        }
                                    })
                                })
                            })
                    } else {
                        prev.payload_owned(prev_idx).map(OwnedPayload::V2)
                    }
            {
                let owned = OwnedEntry {
                    name: prev_entry.name.clone(),
                    dir_name: item.dir_name.clone(),
                    kind: prev_entry.kind,
                    stamp: prev_entry.stamp,
                    aux_stamp: prev_entry.aux_stamp,
                    content_hash: prev_entry.content_hash,
                    payload,
                    enum_index,
                    root_index: item.root_index,
                };
                if save_deadline.is_some() && !reserve_estimate.add(&owned) {
                    return Err(BuildFail::Failed);
                }
                assembled.push(owned);
                continue;
            }
        }

        // Dirty (or hash-check mismatch): build or skip within budget.
        if soft_deadline.is_some_and(|d| d.expired()) {
            incomplete = true;
            continue;
        }
        if present_kind == KIND_DISABLED {
            let owned = OwnedEntry {
                name: item.dir_name.clone(),
                dir_name: item.dir_name.clone(),
                kind: KIND_DISABLED,
                stamp: present_stamp,
                aux_stamp: item.aux_stamp,
                content_hash: 0,
                payload: OwnedPayload::V2(Vec::new()),
                enum_index,
                root_index: item.root_index,
            };
            if save_deadline.is_some() && !reserve_estimate.add(&owned) {
                return Err(BuildFail::Failed);
            }
            assembled.push(owned);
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
        {
            let estimate_bytes = reserve_estimate.finish();
            let reserve = save_reserve_for(
                estimate_bytes,
                pass_throughput(read_bytes, pass_start.elapsed(), prior_bytes),
            )
            .saturating_add(writer_reserve_for(estimate_bytes));
            if reserve >= save_deadline.remaining() {
                incomplete = true;
                break;
            }
        }
        let (owned, bytes_read) = if let Some(entries) = cold_entries.as_mut() {
            (entries[enum_index].take(), 0)
        } else {
            build_dirty_enabled_entry(
                item,
                agent,
                model,
                enum_index,
                present_stamp,
                prefetched,
                soft_deadline,
            )
        };
        read_bytes += bytes_read;
        match owned {
            Some(entry) => {
                if save_deadline.is_some() && !reserve_estimate.add(&entry) {
                    return Err(BuildFail::Failed);
                }
                assembled.push(entry);
            }
            None => incomplete = true,
        }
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
            entry.payload = OwnedPayload::V2(Vec::new());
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
                assembled[pos].payload = OwnedPayload::V2(Vec::new());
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
    let new_entries: Vec<IncrementalEntry<'_>> = assembled
        .iter()
        .map(|e| IncrementalEntry {
            name: &e.name,
            dir_name: &e.dir_name,
            kind: e.kind,
            stamp: e.stamp,
            aux_stamp: e.aux_stamp,
            content_hash: e.content_hash,
            payload: match &e.payload {
                OwnedPayload::V2(payload) => EntrySource::V2(payload),
                OwnedPayload::Parts { parts, .. } => EntrySource::Parts(parts.as_ref()),
                OwnedPayload::ReusedCompact { prev_index, .. } => EntrySource::Reused(*prev_index),
            },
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
    let writer_deadline = save_deadline.map(|save_deadline| {
        let estimate_bytes = reserve_estimate.finish();
        let write_reserve = save_reserve_for(
            estimate_bytes,
            pass_throughput(read_bytes, pass_start.elapsed(), prior_bytes),
        );
        crate::Deadline::after(save_deadline.remaining().saturating_sub(write_reserve))
    });
    let built = if save_deadline.is_none() {
        build_file_and_index_incremental(
            &new_entries,
            complete,
            previous,
            full_rebuild,
            writer_deadline,
        )
    } else {
        build_file_and_index_incremental_with_save_deadline(
            &new_entries,
            complete,
            previous,
            full_rebuild,
            writer_deadline,
            save_deadline,
        )
    };
    let (bytes, index) = built.ok_or(BuildFail::Failed)?;
    let produced_matches = index.entries().len() == assembled.len()
        && index
            .entries()
            .iter()
            .zip(&assembled)
            .all(|(produced, entry)| {
                produced.name == entry.name
                    && produced.dir_name == entry.dir_name
                    && produced.kind == entry.kind
                    && produced.stamp == entry.stamp
                    && produced.aux_stamp == entry.aux_stamp
                    && produced.content_hash == entry.content_hash
            });
    let complete = complete && produced_matches && index.complete();
    let mut verified: Vec<VerifiedSkill> = Vec::new();
    let mut assembled_at = 0usize;
    let mut produced_at = 0usize;
    while assembled_at < assembled.len() && produced_at < index.entries().len() {
        let entry = &assembled[assembled_at];
        let produced = &index.entries()[produced_at];
        match entry.name.as_bytes().cmp(produced.name.as_bytes()) {
            std::cmp::Ordering::Less => assembled_at += 1,
            std::cmp::Ordering::Greater => produced_at += 1,
            std::cmp::Ordering::Equal => {
                if entry.kind == KIND_ENABLED
                    && produced.kind == KIND_ENABLED
                    && entry.dir_name == produced.dir_name
                    && entry.stamp == produced.stamp
                    && entry.aux_stamp == produced.aux_stamp
                    && entry.content_hash == produced.content_hash
                {
                    let item = &enumerated[entry.enum_index];
                    verified.push(VerifiedSkill {
                        entry_index: produced_at,
                        name: produced.name.clone(),
                        doc_path: item.doc_path.clone(),
                        dir_path: item.dir_path.clone(),
                    });
                }
                assembled_at += 1;
                produced_at += 1;
            }
        }
    }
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
    is_used: impl Fn(usize) -> bool,
    pred: impl Fn(&crate::index::EntryMeta) -> bool,
) -> Option<(usize, &'a crate::index::EntryMeta)> {
    candidates
        .iter()
        .find(|(i, e)| !is_used(*i) && pred(e))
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

fn has_mirror_entries(index: &IndexFile) -> bool {
    // Enabled entries have unique names. A second entry for the same
    // identity must have the explicit mirror kind.
    index
        .entries()
        .iter()
        .any(|entry| entry.kind == KIND_MIRROR)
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
        std::collections::HashMap::with_capacity(index.entry_count());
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
    let mut verified: Vec<VerifiedSkill> = Vec::with_capacity(present_count);
    let recheck_mirrors = hash_racy && has_mirror_entries(index);
    let mut matched_item = if recheck_mirrors {
        vec![None; index.entry_count()]
    } else {
        Vec::new()
    };
    let mut used_entries = vec![false; index.entry_count()];
    for (item_pos, item) in enumerated.iter().enumerate() {
        let (present_kind, present_stamp) = if let Some(stamp) = item.doc_stamp {
            (KIND_ENABLED, stamp)
        } else if let Some(stamp) = item.disabled_stamp {
            (KIND_DISABLED, stamp)
        } else {
            continue;
        };
        let (entry_index, entry) = by_dir.get(item.dir_name.as_str()).and_then(|candidates| {
            find_unused(
                candidates,
                |i| used_entries.get(i).copied().unwrap_or(false),
                |e| {
                    let kind_ok = e.kind == present_kind
                        || ((e.kind == KIND_SKIPPED || e.kind == KIND_MIRROR)
                            && (present_kind == KIND_ENABLED || present_kind == KIND_DISABLED));
                    kind_ok
                        && e.stamp == present_stamp
                        && e.aux_stamp == item.aux_stamp
                        && (e.kind != KIND_ENABLED || valid_skill_name(&e.name))
                },
            )
        })?;
        used_entries[entry_index] = true;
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
    if recheck_mirrors {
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
    if !has_mirror_entries(index) {
        return Vec::new();
    }
    let mut by_dir: std::collections::HashMap<&str, Vec<(usize, &crate::index::EntryMeta)>> =
        std::collections::HashMap::with_capacity(index.entry_count());
    for (i, e) in index.entries().iter().enumerate() {
        by_dir.entry(e.dir_name.as_str()).or_default().push((i, e));
    }
    let mut used: Vec<bool> = vec![false; index.entry_count()];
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
        if let Some((entry_index, _entry)) = find_unused(
            candidates,
            |i| used.get(i).copied().unwrap_or(false),
            |e| {
                let kind_ok = e.kind == present_kind
                    || ((e.kind == KIND_SKIPPED || e.kind == KIND_MIRROR)
                        && (present_kind == KIND_ENABLED || present_kind == KIND_DISABLED));
                kind_ok
                    && e.stamp == present_stamp
                    && e.aux_stamp == item.aux_stamp
                    && (e.kind != KIND_ENABLED || valid_skill_name(&e.name))
            },
        ) {
            used[entry_index] = true;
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
/// instead of staying silent forever. Patches the flag and checksum
/// in place on the stored bytes, avoiding payload decode/re-encode.
#[must_use]
pub fn complete_bytes(index: &IndexFile) -> Option<Vec<u8>> {
    index.completed_bytes()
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
    use std::time::Duration;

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

    type EnumView = (
        usize,
        String,
        PathBuf,
        PathBuf,
        Option<FileStamp>,
        bool,
        Option<FileStamp>,
        FileStamp,
    );

    fn enum_view(skills: &[EnumeratedSkill]) -> Vec<EnumView> {
        skills
            .iter()
            .map(|s| {
                (
                    s.root_index,
                    s.dir_name.clone(),
                    s.dir_path.clone(),
                    s.doc_path.clone(),
                    s.doc_stamp,
                    s.doc_is_file,
                    s.disabled_stamp,
                    s.aux_stamp,
                )
            })
            .collect()
    }

    #[test]
    fn parallel_prefetch_matches_sequential_on_mixed_tree() {
        let base = temp_dir("parity");
        let root1 = base.join("root1");
        let root2 = base.join("root2");
        std::fs::create_dir_all(&root1).expect("root1");
        std::fs::create_dir_all(&root2).expect("root2");
        write_skill(&root1, "enabled", &good("alpha", "Alpha", "body"));
        let disabled = root1.join("disabled-only");
        std::fs::create_dir_all(&disabled).expect("disabled dir");
        std::fs::write(
            disabled.join("SKILL.md.disabled"),
            good("disabled-one", "Disabled", "body"),
        )
        .expect("disabled doc");
        std::fs::create_dir_all(root1.join("empty")).expect("empty dir");
        std::fs::write(root1.join("plain-file"), b"not a directory").expect("plain file");
        let aux = root1.join("with-aux");
        std::fs::create_dir_all(aux.join("agents")).expect("aux agents");
        std::fs::write(
            aux.join("SKILL.md"),
            good("with-aux", "Codex metadata", "body"),
        )
        .expect("aux skill");
        std::fs::write(aux.join("agents").join("openai.yaml"), "interface: x\n")
            .expect("aux metadata");
        // Same folder name in two roots: both are root-qualified candidates.
        write_skill(&root2, "enabled", &good("beta", "Beta", "body"));
        #[cfg(unix)]
        {
            let target = root1.join("real-target");
            std::fs::create_dir_all(&target).expect("target dir");
            std::fs::write(
                target.join("SKILL.md"),
                good("linked-target", "Linked", "body"),
            )
            .expect("target doc");
            std::os::unix::fs::symlink("real-target", root1.join("linked-target"))
                .expect("dir symlink");
            std::os::unix::fs::symlink("plain-file", root1.join("file-link"))
                .expect("file symlink");
            std::os::unix::fs::symlink("missing-target", root1.join("broken-link"))
                .expect("broken symlink");
        }
        // macOS and Windows refuse a folder name that is not Unicode.
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::ffi::OsStringExt;
            let non_utf8 = root1.join(std::ffi::OsString::from_vec(vec![b'b', 0xFF, b'n']));
            std::fs::create_dir_all(&non_utf8).expect("non-utf8 dir");
            std::fs::write(non_utf8.join("SKILL.md"), good("bad-name", "Bad", "body"))
                .expect("non-utf8 doc");
        }
        let folders = [root1, root2];
        for agent in ["claude-code", "codex"] {
            let sequential = enumerate_with_workers(&folders, agent, None, Some(1))
                .expect("sequential enumerate");
            let auto = enumerate(&folders, agent, None).expect("auto enumerate");
            assert_eq!(enum_view(&sequential.0), enum_view(&auto.0));
            assert_eq!((sequential.1, sequential.2), (auto.1, auto.2));
            for workers in [2usize, 4, 8] {
                let parallel = enumerate_with_workers(&folders, agent, None, Some(workers))
                    .expect("parallel enumerate");
                assert_eq!(
                    enum_view(&sequential.0),
                    enum_view(&parallel.0),
                    "agent={agent} workers={workers}"
                );
                assert_eq!(
                    (sequential.1, sequential.2),
                    (parallel.1, parallel.2),
                    "agent={agent} workers={workers}"
                );
            }
            assert!(sequential.1, "tree scan is complete");
            assert!(!sequential.2, "tree is below SKILL_LIMIT");
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn parallel_prefetch_rejects_expired_deadline_and_stops_workers() {
        let base = temp_dir("parity-deadline");
        let folder = base.join("skills");
        for i in 0..4 {
            write_skill(
                &folder,
                &format!("s{i}"),
                &good(&format!("s{i}"), "Skill", "body"),
            );
        }
        let past = Deadline::after(std::time::Duration::ZERO);
        assert!(past.expired());
        assert!(
            enumerate_with_workers(
                std::slice::from_ref(&folder),
                "claude-code",
                Some(past),
                Some(1)
            )
            .is_none()
        );
        assert!(
            enumerate_with_workers(
                std::slice::from_ref(&folder),
                "claude-code",
                Some(past),
                Some(4)
            )
            .is_none()
        );
        let collected = vec![
            (0usize, "s0".to_owned(), folder.join("s0"), Some(true)),
            (0usize, "s1".to_owned(), folder.join("s1"), Some(true)),
        ];
        let slots =
            stat_folders_parallel(&collected, "claude-code", Some(past), 2).expect("worker spawn");
        assert_eq!(slots.len(), 2);
        assert!(slots.iter().all(Option::is_none));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn missing_prefetched_slot_matches_a_deadline_hit() {
        let base = temp_dir("parity-missing-slot");
        let folder = base.join("skills");
        for i in 0..3 {
            write_skill(
                &folder,
                &format!("s{i}"),
                &good(&format!("s{i}"), "Skill", "body"),
            );
        }
        let names = ["s0", "s1", "s2"];
        let collected: Vec<(usize, String, PathBuf, Option<bool>)> = names
            .iter()
            .map(|name| (0usize, (*name).to_owned(), folder.join(name), Some(true)))
            .collect();
        let first = stat_folder(&collected[0].2, collected[0].3, "claude-code");
        let third = stat_folder(&collected[2].2, collected[2].3, "claude-code");
        let slots = Some(vec![Some(first), None, Some(third)]);
        let (out, complete, over_limit) = finish_enumerate(collected, slots, "claude-code", None);
        assert_eq!(out.len(), 1, "folder after the missing slot is not claimed");
        assert_eq!(out[0].dir_name, "s0");
        assert!(!complete, "missing prefetched slot means incomplete scan");
        assert!(!over_limit);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn parallel_prefetch_matches_sequential_over_skill_limit() {
        let base = temp_dir("parity-overlimit");
        let folder = base.join("skills");
        std::fs::create_dir_all(&folder).expect("skills root");
        for i in 0..=SKILL_LIMIT {
            let dir = folder.join(format!("s{i:05}"));
            std::fs::create_dir_all(&dir).expect("skill dir");
            std::fs::write(dir.join("SKILL.md"), b"x").expect("skill doc");
        }
        let sequential =
            enumerate_with_workers(std::slice::from_ref(&folder), "claude-code", None, Some(1))
                .expect("sequential");
        let parallel =
            enumerate_with_workers(std::slice::from_ref(&folder), "claude-code", None, Some(4))
                .expect("parallel");
        assert_eq!(sequential.0.len(), SKILL_LIMIT + 1);
        assert_eq!(enum_view(&sequential.0), enum_view(&parallel.0));
        assert_eq!(
            (sequential.1, sequential.2),
            (false, true),
            "5,001st candidate stops with over_limit"
        );
        assert_eq!((parallel.1, parallel.2), (sequential.1, sequential.2));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn cold_build_and_deadline_build_produce_same_entries() {
        let base = temp_dir("parallel-cold");
        let folders = [base.join("primary"), base.join("mirror")];
        for i in 0..12 {
            let name = format!("skill-{i:02}");
            write_skill(
                &folders[0],
                &name,
                &good(&name, "Handle test documents", "Body"),
            );
        }
        write_skill(&folders[0], "malformed", "---\nname: malformed\n");
        let disabled = write_skill(&folders[0], "off", &good("off", "Disabled", "Body"));
        std::fs::rename(&disabled, disabled.with_file_name("SKILL.md.disabled")).unwrap();
        let mirror = good("pdf-tools", "Handle PDF documents", "Fill and merge a PDF");
        for folder in &folders {
            write_skill(folder, "pdf-tools", &mirror);
        }
        let catalogue = enumerated(&folders, "codex");
        let deadline = Deadline::after(std::time::Duration::from_secs(30));
        let sequential =
            build_partial_enumerated(&catalogue, "codex", true, Some(deadline), None, None)
                .unwrap();
        let cold = build_partial_enumerated(&catalogue, "codex", true, None, None, None).unwrap();
        assert!(sequential.complete && cold.complete);
        assert_eq!(sequential.bytes.len(), cold.bytes.len());
        // The build timestamp and its dependent checksum may differ.
        let end = cold.bytes.len() - 8;
        assert_eq!(sequential.bytes[..32], cold.bytes[..32]);
        assert_eq!(sequential.bytes[40..end], cold.bytes[40..end]);
        std::fs::remove_dir_all(&base).unwrap();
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

    // Windows does not allow this folder name.
    #[cfg(not(windows))]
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

    // Windows does not allow this folder name.
    #[cfg(not(windows))]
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
        let doc = write_skill(&folder, "alpha", &good("alpha", "First", "body"));
        // Older than the index even where the clock ticks slowly: a skill
        // saved in the same tick is only accepted after hashing it.
        std::fs::File::options()
            .write(true)
            .open(&doc)
            .and_then(|file| {
                file.set_modified(std::time::SystemTime::now() - Duration::from_secs(60))
            })
            .expect("older skill");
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

    #[test]
    fn save_reserve_estimate_tracks_compact_size_without_inflation() {
        let model = crate::semantic::Model::embedded().expect("model");
        let mut assembled = Vec::new();
        for i in 0..20 {
            let name = format!("skill-{i:02}");
            let payload = crate::semantic::build_skill(
                model,
                &name,
                "shared workflow document review report",
                "shared body tokens plan analyze verify",
            )
            .expect("entry")
            .as_bytes()
            .to_vec();
            assembled.push(OwnedEntry {
                name: name.clone(),
                dir_name: name,
                kind: KIND_ENABLED,
                stamp: FileStamp::ZERO,
                aux_stamp: FileStamp::ZERO,
                content_hash: 0,
                payload: OwnedPayload::V2(payload),
                enum_index: i,
                root_index: 0,
            });
        }
        let estimated = estimated_bytes(&assembled, None);
        let entries: Vec<crate::index::NewEntry<'_>> = assembled
            .iter()
            .map(|entry| {
                let OwnedPayload::V2(payload) = &entry.payload else {
                    panic!("v2 payload");
                };
                crate::index::NewEntry {
                    name: &entry.name,
                    dir_name: &entry.dir_name,
                    kind: entry.kind,
                    stamp: entry.stamp,
                    aux_stamp: entry.aux_stamp,
                    content_hash: entry.content_hash,
                    payload,
                }
            })
            .collect();
        let actual = crate::index::build_file(&entries, true)
            .expect("compact build")
            .len();
        assert!(estimated >= actual, "est={estimated} actual={actual}");
        assert!(
            estimated <= actual + actual / 4 + 4096,
            "inflated est={estimated} actual={actual}"
        );
    }

    fn test_v2_payload(mut terms: Vec<(Vec<u8>, (i16, i16, i16))>) -> Vec<u8> {
        terms.sort_by(|a, b| a.0.cmp(&b.0));
        let mut out = Vec::new();
        out.extend_from_slice(&1u32.to_le_bytes());
        out.extend_from_slice(&u32::try_from(terms.len()).expect("count").to_le_bytes());
        for (term, (wn, wd, wb)) in terms {
            out.extend_from_slice(&u32::try_from(term.len()).expect("len").to_le_bytes());
            out.extend_from_slice(&term);
            for weight in [wn, wd, wb] {
                out.extend_from_slice(&weight.to_le_bytes());
            }
        }
        out.extend_from_slice(&1.0f32.to_le_bytes());
        out.push(0);
        assert!(crate::semantic::SkillEntry::validate_entry_bytes(&out));
        out
    }

    fn test_owned_v2(index: usize, name: &str, payload: Vec<u8>) -> OwnedEntry {
        OwnedEntry {
            name: name.to_owned(),
            dir_name: name.to_owned(),
            kind: KIND_ENABLED,
            stamp: FileStamp::ZERO,
            aux_stamp: FileStamp::ZERO,
            content_hash: 0,
            payload: OwnedPayload::V2(payload),
            enum_index: index,
            root_index: 0,
        }
    }

    #[test]
    fn save_reserve_estimate_is_upper_bound_for_all_sources() {
        // (a) Reused rows from a large-dictionary base: previous
        // dictionary records + permutation must be included.
        let mut names = Vec::new();
        let mut payloads: Vec<Vec<u8>> = Vec::new();
        for i in 0..100 {
            names.push(format!("skill-{i:03}"));
            let terms = (0..20)
                .map(|j| {
                    (
                        format!("dictionary{i:03}term{j:02}payload").into_bytes(),
                        (1, 2, 3),
                    )
                })
                .collect();
            payloads.push(test_v2_payload(terms));
        }
        let new_entries: Vec<crate::index::NewEntry<'_>> = names
            .iter()
            .zip(&payloads)
            .map(|(name, payload)| crate::index::NewEntry {
                name,
                dir_name: name,
                kind: KIND_ENABLED,
                stamp: FileStamp::ZERO,
                aux_stamp: FileStamp::ZERO,
                content_hash: 0,
                payload,
            })
            .collect();
        let (_, base) = crate::index::build_file_and_index(&new_entries, true).expect("base");
        assert!(base.dictionary_records_len() > 10_000);
        let reused: Vec<OwnedEntry> = base
            .entries()
            .iter()
            .enumerate()
            .map(|(i, entry)| OwnedEntry {
                name: entry.name.clone(),
                dir_name: entry.dir_name.clone(),
                kind: entry.kind,
                stamp: entry.stamp,
                aux_stamp: entry.aux_stamp,
                content_hash: entry.content_hash,
                payload: OwnedPayload::ReusedCompact {
                    prev_index: i,
                    canonical_len: base.decoded_payload_len(i).expect("decoded"),
                    compact_len: base.stored_payload_len(i).expect("stored"),
                    row_term_count: base.stored_row_term_count(i).expect("terms"),
                },
                enum_index: i,
                root_index: 0,
            })
            .collect();
        let estimated_reused = estimated_bytes(&reused, Some(&base));
        let inc_entries: Vec<crate::index::IncrementalEntry<'_>> = base
            .entries()
            .iter()
            .enumerate()
            .map(|(i, entry)| crate::index::IncrementalEntry {
                name: &entry.name,
                dir_name: &entry.dir_name,
                kind: entry.kind,
                stamp: entry.stamp,
                aux_stamp: entry.aux_stamp,
                content_hash: entry.content_hash,
                payload: crate::index::EntrySource::Reused(i),
            })
            .collect();
        let (actual_reused, _) = crate::index::build_file_and_index_incremental(
            &inc_entries,
            true,
            Some(&base),
            false,
            None,
        )
        .expect("incremental reused");
        assert!(
            estimated_reused >= actual_reused.len(),
            "reused est={estimated_reused} actual={}",
            actual_reused.len()
        );

        // (b) Fresh catalogue with >65,536 unique terms: wide IDs and
        // union term bytes are exact/upper, not narrow defaults.
        let chunk = 33_000usize;
        let huge_payloads: Vec<Vec<u8>> = [0usize, chunk]
            .iter()
            .map(|&start| {
                let terms = (start..start + chunk)
                    .map(|i| (format!("{i:05}").into_bytes(), (1, 2, 3)))
                    .collect();
                test_v2_payload(terms)
            })
            .collect();
        let huge_owned = vec![
            test_owned_v2(0, "a", huge_payloads[0].clone()),
            test_owned_v2(1, "b", huge_payloads[1].clone()),
        ];
        let estimated_huge = estimated_bytes(&huge_owned, None);
        let huge_entries: Vec<crate::index::NewEntry<'_>> = ["a", "b"]
            .iter()
            .enumerate()
            .map(|(i, name)| crate::index::NewEntry {
                name,
                dir_name: name,
                kind: KIND_ENABLED,
                stamp: FileStamp::ZERO,
                aux_stamp: FileStamp::ZERO,
                content_hash: 0,
                payload: &huge_payloads[i],
            })
            .collect();
        let (huge_actual_bytes, huge_index) =
            crate::index::build_file_and_index(&huge_entries, true).expect("huge compact");
        assert_eq!(huge_index.term_id_width(), crate::index::TERM_ID_WIDTH_WIDE);
        assert_eq!(huge_index.dictionary_term_count(), 66_000);
        assert!(
            estimated_huge >= huge_actual_bytes.len(),
            "huge est={estimated_huge} actual={}",
            huge_actual_bytes.len()
        );

        // (c) Incremental save with a large dead dictionary: the old
        // dictionary records and full permutation are copied.
        let new_term_payload = test_v2_payload(vec![
            (b"dictionary000term00payload".to_vec(), (1, 2, 3)),
            (b"zzznewterm".to_vec(), (7, 8, 9)),
        ]);
        let mut edited_owned = vec![test_owned_v2(0, "skill-000", new_term_payload.clone())];
        edited_owned.extend(reused.iter().skip(1).cloned());
        let estimated_dead = estimated_bytes(&edited_owned, Some(&base));
        let edited_entries: Vec<crate::index::IncrementalEntry<'_>> = base
            .entries()
            .iter()
            .enumerate()
            .map(|(i, entry)| {
                if i == 0 {
                    crate::index::IncrementalEntry {
                        name: &entry.name,
                        dir_name: &entry.dir_name,
                        kind: entry.kind,
                        stamp: entry.stamp,
                        aux_stamp: entry.aux_stamp,
                        content_hash: entry.content_hash,
                        payload: crate::index::EntrySource::V2(&new_term_payload),
                    }
                } else {
                    crate::index::IncrementalEntry {
                        name: &entry.name,
                        dir_name: &entry.dir_name,
                        kind: entry.kind,
                        stamp: entry.stamp,
                        aux_stamp: entry.aux_stamp,
                        content_hash: entry.content_hash,
                        payload: crate::index::EntrySource::Reused(i),
                    }
                }
            })
            .collect();
        let (dead_actual, dead_index) = crate::index::build_file_and_index_incremental(
            &edited_entries,
            true,
            Some(&base),
            false,
            None,
        )
        .expect("dead dictionary incremental");
        assert!(
            dead_index.dictionary_records_len() >= base.dictionary_records_len(),
            "old dictionary records retained"
        );
        assert!(
            estimated_dead >= dead_actual.len(),
            "dead dict est={estimated_dead} actual={}",
            dead_actual.len()
        );
    }

    #[test]
    fn cold_parts_writer_matches_v2_payloads_and_ranking() {
        let base = temp_dir("parts-cold");
        let folder = base.join("skills");
        let skills = [
            (
                "alpha-calendar",
                "Schedule calendar meetings and resolve conflicts",
                "calendar meeting schedule focus review",
            ),
            (
                "beta-image",
                "Resize and crop images and pictures",
                "image dimensions width height resize",
            ),
            (
                "gamma-csv",
                "Clean CSV spreadsheets and rows of data",
                "columns rows data cleaning spreadsheet",
            ),
        ];
        for (name, desc, body) in skills {
            write_skill(&folder, name, &good(name, desc, body));
        }
        let (index, _) =
            build_index(std::slice::from_ref(&folder), "codex", None).expect("cold build");
        let model = crate::semantic::Model::embedded().expect("model");
        let mut reference_payloads = Vec::new();
        let mut names = Vec::new();
        for (name, desc, body) in skills {
            let expected = crate::semantic::build_skill(model, name, desc, body)
                .expect("entry")
                .as_bytes()
                .to_vec();
            let entry = index.entry_by_name(name).expect("built entry");
            let idx = index.entry_index_of(entry).expect("entry index");
            assert_eq!(index.payload(idx), Some(expected.as_slice()));
            reference_payloads.push(expected);
            names.push(name);
        }
        let prompts = [
            "schedule calendar meeting",
            "resize image width height",
            "clean csv spreadsheet rows",
            "unrelated nonsense",
        ];
        for prompt in prompts {
            let reference = crate::semantic::rank_lazy_with_deadline(
                model,
                &reference_payloads
                    .iter()
                    .map(Vec::as_slice)
                    .collect::<Vec<_>>(),
                &names,
                prompt,
                None,
            )
            .expect("v2 rank");
            let got = crate::rank::rank_entries(&index, &index.enabled_entries(), prompt, 10, None);
            assert_eq!(reference.len(), got.len(), "prompt={prompt}");
            for (a, b) in reference.iter().zip(&got) {
                assert_eq!(names[a.skill_id], b.entry.name, "prompt={prompt}");
                assert_eq!(a.score.to_bits(), b.score.to_bits(), "prompt={prompt}");
                assert_eq!(a.fire.to_bits(), b.fire.to_bits(), "prompt={prompt}");
            }
        }
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn incremental_single_edit_ranking_matches_fresh_full_build() {
        let base = temp_dir("incremental-rank");
        let folder = base.join("skills");
        let skills = [
            (
                "alpha-calendar",
                "Schedule calendar meetings and resolve conflicts",
                "calendar meeting schedule focus review",
            ),
            (
                "beta-image",
                "Resize and crop images and pictures",
                "image dimensions width height resize",
            ),
            (
                "gamma-csv",
                "Clean CSV spreadsheets and rows of data",
                "columns rows data cleaning spreadsheet",
            ),
            (
                "delta-pdf",
                "Make PDF files from documents and render pages",
                "pdf pages rendering documents",
            ),
        ];
        for (name, desc, body) in skills {
            write_skill(&folder, name, &good(name, desc, body));
        }
        let folders = [folder.clone()];
        let cold = build_partial(&folders, "codex", None, None, None, None).expect("cold build");
        assert!(cold.complete);
        assert!(cold.index.is_compact());
        let old_index = cold.index;

        // Edit exactly one skill: new terms must append, clean rows copy.
        write_skill(
            &folder,
            "delta-pdf",
            &good(
                "delta-pdf",
                "Updated PDF merging extraction and OCR document workflow",
                "uniquedeltatoken pdf merge extract pages",
            ),
        );
        let deadline = Deadline::after(std::time::Duration::from_secs(30));
        let incremental = build_partial(
            &folders,
            "codex",
            Some(deadline),
            Some(deadline),
            Some(deadline),
            Some(&old_index),
        )
        .expect("incremental build");
        assert!(incremental.complete);
        assert!(incremental.index.is_compact());
        let old_alpha = old_index
            .entry_by_name("alpha-calendar")
            .expect("old alpha");
        let old_alpha_index = old_index.entry_index_of(old_alpha).expect("old idx");
        let new_alpha = incremental
            .index
            .entry_by_name("alpha-calendar")
            .expect("new alpha");
        let new_alpha_index = incremental
            .index
            .entry_index_of(new_alpha)
            .expect("new idx");
        assert_eq!(
            incremental.index.compact_payload(new_alpha_index),
            old_index.compact_payload(old_alpha_index),
            "clean row must be copied byte-for-byte"
        );

        let fresh = build_partial(&folders, "codex", None, None, None, None).expect("fresh build");
        assert!(fresh.complete);
        assert!(fresh.index.is_compact());
        let prompts = [
            "render pdf document pages",
            "resize image width height",
            "clean csv spreadsheet rows",
            "schedule calendar meeting",
            "uniquedeltatoken extraction workflow",
            "nonsense unrelated request",
        ];
        let left_enabled = incremental.index.enabled_entries();
        let right_enabled = fresh.index.enabled_entries();
        assert_eq!(left_enabled.len(), right_enabled.len());
        for prompt in prompts {
            let left =
                crate::rank::rank_entries(&incremental.index, &left_enabled, prompt, 10, None);
            let right = crate::rank::rank_entries(&fresh.index, &right_enabled, prompt, 10, None);
            assert_eq!(left.len(), right.len(), "prompt={prompt:?}");
            for (a, b) in left.iter().zip(&right) {
                assert_eq!(a.entry.name, b.entry.name, "prompt={prompt:?}");
                assert_eq!(
                    a.score.to_bits(),
                    b.score.to_bits(),
                    "prompt={prompt:?} name={}",
                    a.entry.name
                );
                assert_eq!(
                    a.fire.to_bits(),
                    b.fire.to_bits(),
                    "prompt={prompt:?} name={}",
                    a.entry.name
                );
            }
        }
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

    fn numbered_body() -> String {
        (0..200)
            .map(|i| format!("term{i:03}"))
            .collect::<Vec<_>>()
            .join(" ")
    }

    fn write_numbered(folder: &Path, prefix: &str, count: usize, body: &str) {
        for i in 0..count {
            let name = format!("{prefix}{i:02}");
            let desc = format!("Handle {name} documents");
            write_skill(folder, &name, &good(&name, &desc, body));
        }
    }

    #[test]
    fn cold_writer_expiry_banks_durable_prefix_and_resumes() {
        let _ = crate::semantic::Model::embedded();
        let base = temp_dir("cold-writer-expiry");
        let folder = base.join("skills");
        let body = numbered_body();
        write_numbered(&folder, "skill-", 64, &body);
        let enumerated = enumerated(std::slice::from_ref(&folder), "codex");
        let save_deadline = Deadline::after(Duration::from_secs(5));
        let guard = crate::index::expire_writer_after_entries(1);
        let outcome =
            build_partial_enumerated(&enumerated, "codex", true, None, Some(save_deadline), None)
                .expect("cold partial");
        drop(guard);
        assert!(!outcome.complete, "writer expiry must stay incomplete");
        assert_eq!(
            outcome.index.entry_count(),
            1,
            "expired writer banks the minimal progress prefix"
        );
        assert_eq!(enabled_names(&outcome.index), vec!["skill-00"]);
        assert_eq!(outcome.verified.len(), 1);
        assert_eq!(outcome.verified[0].name, "skill-00");
        let picker = base.join("picker");
        let durable_save = Deadline::after(Duration::from_secs(5));
        assert!(save_index(
            &picker,
            "codex",
            &outcome.bytes,
            Some(durable_save)
        ));
        let loaded = load_saved(&picker, "codex").expect("durable cold prefix");
        assert_eq!(loaded.entry_count(), 1);
        assert!(!loaded.complete());

        let next_soft = Deadline::after(Duration::from_secs(5));
        let next_save = Deadline::after(Duration::from_secs(5));
        let resumed = build_partial_enumerated(
            &enumerated,
            "codex",
            true,
            Some(next_soft),
            Some(next_save),
            Some(&loaded),
        )
        .expect("resume cold");
        assert!(resumed.complete);
        assert_eq!(resumed.index.entry_count(), 64);
        assert_eq!(enabled_names(&resumed.index).len(), 64);
        assert!(save_index(
            &picker,
            "codex",
            &resumed.bytes,
            Some(next_save)
        ));
        let reloaded = load_saved(&picker, "codex").expect("complete cold resume");
        assert!(reloaded.complete());
        assert_eq!(reloaded.entry_count(), 64);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn incremental_writer_expiry_banks_durable_prefix_and_resumes() {
        let _ = crate::semantic::Model::embedded();
        let base = temp_dir("inc-writer-expiry");
        let folder = base.join("skills");
        let body = numbered_body();
        write_numbered(&folder, "base-", 8, &body);
        let enumerated_base = enumerated(std::slice::from_ref(&folder), "codex");
        let base_outcome =
            build_partial_enumerated(&enumerated_base, "codex", true, None, None, None)
                .expect("base build");
        assert!(base_outcome.complete);
        let picker = base.join("picker");
        assert!(save_index(&picker, "codex", &base_outcome.bytes, None));
        let base_index = load_saved(&picker, "codex").expect("base load");
        let base_len = base_index.entry_count();
        assert_eq!(base_len, 8);

        // Injected writer expiry after the first changed entry.
        write_numbered(&folder, "m-large-", 10, &body);
        let enumerated = enumerated(std::slice::from_ref(&folder), "codex");
        let save_deadline = Deadline::after(Duration::from_secs(5));
        let guard = crate::index::expire_writer_after_entries(base_len + 1);
        let outcome = build_partial_enumerated(
            &enumerated,
            "codex",
            true,
            None,
            Some(save_deadline),
            Some(&base_index),
        )
        .expect("incremental partial");
        drop(guard);
        assert!(!outcome.complete);
        assert_eq!(
            outcome.index.entry_count(),
            base_len + 1,
            "expired writer banks through the first changed entry"
        );
        assert!(outcome.index.entry_by_name("m-large-00").is_some());
        assert!(outcome.index.entry_by_name("m-large-01").is_none());
        let produced_enabled = outcome.index.enabled_entries().len();
        assert_eq!(outcome.verified.len(), produced_enabled);
        let durable_save = Deadline::after(Duration::from_secs(5));
        assert!(save_index(
            &picker,
            "codex",
            &outcome.bytes,
            Some(durable_save)
        ));
        let loaded = load_saved(&picker, "codex").expect("durable incremental prefix");
        assert_eq!(loaded.entry_count(), base_len + 1);
        assert!(!loaded.complete());

        let next_soft = Deadline::after(Duration::from_secs(5));
        let next_save = Deadline::after(Duration::from_secs(5));
        let resumed = build_partial_enumerated(
            &enumerated,
            "codex",
            true,
            Some(next_soft),
            Some(next_save),
            Some(&loaded),
        )
        .expect("resume incremental");
        assert!(resumed.complete);
        assert_eq!(resumed.index.entry_count(), 18);
        assert!(resumed.index.entry_by_name("m-large-09").is_some());
        assert!(save_index(
            &picker,
            "codex",
            &resumed.bytes,
            Some(next_save)
        ));
        let reloaded = load_saved(&picker, "codex").expect("complete resume");
        assert!(reloaded.complete());
        assert_eq!(reloaded.entry_count(), 18);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn tight_deadlines_converge_with_forward_progress_each_prompt() {
        let _ = crate::semantic::Model::embedded();
        let base = temp_dir("tight-converge");
        let folder = base.join("skills");
        let body = numbered_body();
        write_numbered(&folder, "skill-", 64, &body);
        let enumerated = enumerated(std::slice::from_ref(&folder), "codex");
        let picker = base.join("picker");
        let mut previous: Option<IndexFile> = None;
        let mut previous_count = 0usize;
        let mut prompts = 0usize;
        loop {
            prompts += 1;
            assert!(prompts <= 96, "should converge within one prompt per skill");
            let soft = Deadline::after(Duration::from_millis(20));
            let save = Deadline::after(Duration::from_millis(500));
            let outcome = build_partial_enumerated(
                &enumerated,
                "codex",
                true,
                Some(soft),
                Some(save),
                previous.as_ref(),
            )
            .expect("prompt build");
            assert!(save_index(&picker, "codex", &outcome.bytes, Some(save)));
            let loaded = load_saved(&picker, "codex").expect("prompt load");
            assert_eq!(loaded.entry_count(), outcome.index.entry_count());
            assert!(
                loaded.entry_count() > previous_count,
                "prompt {prompts}: {} did not advance past {previous_count}",
                loaded.entry_count()
            );
            previous_count = loaded.entry_count();
            let done = outcome.complete;
            previous = Some(loaded);
            if done {
                break;
            }
        }
        assert_eq!(previous_count, 64);
        let final_index = previous.expect("final index");
        assert!(final_index.complete());
        assert_eq!(enabled_names(&final_index).len(), 64);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn writer_dropped_entry_is_unverified_incomplete_and_rebuilt() {
        let _ = crate::semantic::Model::embedded();
        let base = temp_dir("dropped-rebuilt");
        let folder = base.join("skills");
        let body = numbered_body();
        write_numbered(&folder, "skill-", 32, &body);
        let enumerated = enumerated(std::slice::from_ref(&folder), "codex");
        let save_deadline = Deadline::after(Duration::from_secs(5));
        let guard = crate::index::expire_writer_after_entries(1);
        let first =
            build_partial_enumerated(&enumerated, "codex", true, None, Some(save_deadline), None)
                .expect("partial");
        drop(guard);
        assert!(!first.complete);
        assert_eq!(first.index.entry_count(), 1);
        let dropped = "skill-01";
        assert!(first.index.entry_by_name(dropped).is_none());
        assert!(
            first.verified.iter().all(|v| v.name != dropped),
            "dropped entry must not be reported as verified"
        );
        let picker = base.join("picker");
        let durable_save = Deadline::after(Duration::from_secs(5));
        assert!(save_index(
            &picker,
            "codex",
            &first.bytes,
            Some(durable_save)
        ));
        let loaded = load_saved(&picker, "codex").expect("partial saved");
        assert!(loaded.entry_by_name(dropped).is_none());

        let next_soft = Deadline::after(Duration::from_secs(5));
        let next_save = Deadline::after(Duration::from_secs(5));
        let second = build_partial_enumerated(
            &enumerated,
            "codex",
            true,
            Some(next_soft),
            Some(next_save),
            Some(&loaded),
        )
        .expect("rebuild");
        assert!(second.complete);
        assert!(second.index.entry_by_name(dropped).is_some());
        assert!(
            second.verified.iter().any(|v| v.name == dropped),
            "dropped entry is rebuilt and verified on the next prompt"
        );
        assert!(save_index(&picker, "codex", &second.bytes, Some(next_save)));
        let reloaded = load_saved(&picker, "codex").expect("rebuilt saved");
        assert!(reloaded.complete());
        assert_eq!(reloaded.entry_count(), 32);
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn injected_mid_encode_expiry_finishes_prefix_and_next_prompt_rebuilds() {
        let _ = crate::semantic::Model::embedded();
        let base = temp_dir("mid-encode-expiry");
        let folder = base.join("skills");
        let body = numbered_body();
        write_numbered(&folder, "skill-", 6, &body);
        let mut catalogue = enumerated(std::slice::from_ref(&folder), "codex");
        let picker = base.join("picker");
        let loaded;
        {
            // Cold writer: serialize_parts_full drops after two rows.
            let _guard = crate::index::expire_writer_after_entries(2);
            let soft = Deadline::after(Duration::from_secs(5));
            let save = Deadline::after(Duration::from_secs(5));
            let outcome =
                build_partial_enumerated(&catalogue, "codex", true, Some(soft), Some(save), None)
                    .expect("cold mid-encode partial");
            assert!(!outcome.complete);
            assert!(!outcome.index.complete());
            assert_eq!(outcome.index.entry_count(), 2);
            assert_eq!(enabled_names(&outcome.index), vec!["skill-00", "skill-01"]);
            assert_eq!(outcome.verified.len(), 2);
            let save_deadline = Deadline::after(Duration::from_secs(5));
            assert!(save_index(
                &picker,
                "codex",
                &outcome.bytes,
                Some(save_deadline)
            ));
            loaded = load_saved(&picker, "codex").expect("prefix saved");
            assert_eq!(loaded.entry_count(), 2);
            assert!(!loaded.complete());
        }
        let soft = Deadline::after(Duration::from_secs(5));
        let save = Deadline::after(Duration::from_secs(5));
        let complete = build_partial_enumerated(
            &catalogue,
            "codex",
            true,
            Some(soft),
            Some(save),
            Some(&loaded),
        )
        .expect("cold resume");
        assert!(complete.complete);
        assert_eq!(complete.index.entry_count(), 6);

        // Incremental writer: try_incremental_attempt drops after two rows.
        write_skill(
            &folder,
            "skill-06",
            &good("skill-06", "Handle skill-06 documents", &body),
        );
        write_skill(
            &folder,
            "skill-07",
            &good("skill-07", "Handle skill-07 documents", &body),
        );
        catalogue = enumerated(std::slice::from_ref(&folder), "codex");
        let loaded_inc;
        {
            let _guard = crate::index::expire_writer_after_entries(2);
            let soft = Deadline::after(Duration::from_secs(5));
            let save = Deadline::after(Duration::from_secs(5));
            let outcome = build_partial_enumerated(
                &catalogue,
                "codex",
                true,
                Some(soft),
                Some(save),
                Some(&complete.index),
            )
            .expect("incremental mid-encode partial");
            assert!(!outcome.complete);
            assert!(!outcome.index.complete());
            assert_eq!(outcome.index.entry_count(), 2);
            assert!(outcome.index.entry_by_name("skill-06").is_none());
            let save_deadline = Deadline::after(Duration::from_secs(5));
            assert!(save_index(
                &picker,
                "codex",
                &outcome.bytes,
                Some(save_deadline)
            ));
            loaded_inc = load_saved(&picker, "codex").expect("prefix saved");
            assert_eq!(loaded_inc.entry_count(), 2);
            assert!(!loaded_inc.complete());
        }
        let soft = Deadline::after(Duration::from_secs(5));
        let save = Deadline::after(Duration::from_secs(5));
        let resumed = build_partial_enumerated(
            &catalogue,
            "codex",
            true,
            Some(soft),
            Some(save),
            Some(&loaded_inc),
        )
        .expect("incremental resume");
        assert!(resumed.complete);
        assert_eq!(resumed.index.entry_count(), 8);
        assert!(resumed.index.entry_by_name("skill-06").is_some());
        let _ = std::fs::remove_dir_all(&base);
    }
}
