//! rankB semantic ranking: a strict-mode([[PORT.md]]-exact) Rust port of
//! the frozen reference ranker (`ranker.py` in the maintainer's verified
//! `frozen/rankB` directory).
//!
//! Pipeline per prompt: [`extract_request`] (drop log/code lines from
//! pastes) → field BM25 with fixed reference-corpus idf/averages
//! (equal field weights, capped counters) → prompt vector from the
//! averaged `WordPiece` potion vectors → `score = combo + 180·cosine` →
//! fire `desc + 50·cosine − 5·shape_cue`, fired iff strictly greater
//! than [`THRESH_STRICT`] (42.0). Only the strict operating point is
//! shipped; the reference's balanced/default modes are not ported.
//!
//! The reference tables (vocabulary, 15,000×256 int8 vectors with
//! scales, reference idf statistics) live in one versioned,
//! per-section-checksummed blob, `data/rankb.bin`, produced by
//! `tools/pack_data.py` from the frozen `index_data` and embedded with
//! `include_bytes!` ([`Model::embedded`]). Loading validates the
//! header only and allocates nothing: vocabulary and reference terms
//! are searched in place by binary search over offset tables, and
//! vector rows are touched per prompt, so only their pages fault in.
//! Full blob checksums are opt-in ([`Model::validate_all`], for tests
//! and `--self-check`). Per-skill work is isolated in
//! [`build_skill`]/[`SkillEntry`]: every weight and vector depends
//! only on that skill (the reference statistics are fixed), so
//! entries are cached per skill in the single-file index and
//! ranked lazily in place by [`rank_lazy_with_deadline`] — no global
//! merge and no copied vectors on the prompt path. Scores and the
//! strict threshold are absolute, so a pick is the same on every
//! sub-catalogue containing the same skills (ties break by skill
//! name, byte order, exactly as the reference).
//!
//! Folding/character classes mirror `CPython` semantics via the
//! generated tables in `semantic/tables.rs` (`tools/gen_fold.py`):
//! full lower-casing (with the final-sigma rule), NFKD decomposition
//! with combining marks dropped, and Python's `isalpha`/`isalnum`/
//! `isdigit`/`isdecimal`/`isspace` sets as codepoint ranges. Hangul
//! syllables decompose algorithmically. No crates, no `unsafe`.

mod tables;

use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::sync::OnceLock;

use tables::{
    ALNUM_RANGES, ALPHA_RANGES, CASE_IGNORABLE_RANGES, DECIMAL_RANGES, DIGIT_RANGES, SPACE_RANGES,
};

/// BM25 saturation (Robertson et al. default, as in the reference).
pub const BM25_K1: f64 = 1.2;
/// BM25 length-normalisation (reference value).
pub const BM25_B: f64 = 0.75;
/// Rank-score cosine weight: `score = combo + VEC_ALPHA * cosine`.
pub const VEC_ALPHA: f64 = 180.0;
/// Fire-score cosine weight.
pub const FIRE_COS: f64 = 50.0;
/// Fire-score shape-cue penalty.
pub const FIRE_SHAPE_PENALTY: f64 = 5.0;
/// The strict operating point: fire iff `fire > THRESH_STRICT`.
pub const THRESH_STRICT: f64 = 42.0;
/// Field weights are stored at this scale as i16 (reference on-disk form).
pub const WEIGHT_SCALE: f64 = 256.0;
/// Prompt length after extraction, in chars.
pub const PROMPT_MAX_CHARS: usize = 4000;
/// Extract-request input cap, in chars.
pub const EXTRACT_MAX_CHARS: usize = 1_000_000;
/// Distinct query tokens scored for BM25.
pub const MAX_QUERY_TERMS: usize = 256;
/// `WordPiece` ids averaged into a vector (prompt and skill descriptions).
pub const VEC_MAX_TOKENS: usize = 512;
/// Description distinct-term cap at build time.
pub const DESC_MAX_DISTINCT: usize = 90;
/// Description per-term count cap at build time.
pub const DESC_TF_CAP: u32 = 3;
/// Body per-term count cap at build time.
pub const BODY_TF_CAP: u32 = 6;
/// Body tokens considered at build time.
pub const BODY_MAX_TOKENS: usize = 6000;

const BLOB_MAGIC: &[u8; 8] = b"SNECKRB1";
const BLOB_VERSION: u32 = 2;
/// Blob header length in bytes (includes the per-section FNV
/// checksums and the header checksum).
pub const BLOB_HEADER_LEN: usize = 288;
const MAX_VOCAB: usize = 1_000_000;
const MAX_REF_TERMS: usize = 10_000_000;
pub(crate) const MAX_DIM: usize = 4096;
const FNV_OFFSET: u64 = 0xCBF2_9CE4_8422_2325;
const FNV_PRIME: u64 = 0x0000_0100_0000_01B3;

/// A failure to parse the embedded blob or a skill entry. The
/// payload names the failing piece; parsing never panics.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SemanticError(&'static str);

impl SemanticError {
    const fn new(message: &'static str) -> Self {
        SemanticError(message)
    }
}

impl std::fmt::Display for SemanticError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.0)
    }
}

impl std::error::Error for SemanticError {}

type Result<T> = std::result::Result<T, SemanticError>;

fn fnv1a64_update(mut hash: u64, data: &[u8]) -> u64 {
    for &byte in data {
        hash ^= u64::from(byte);
        hash = hash.wrapping_mul(FNV_PRIME);
    }
    hash
}

fn fnv1a64(data: &[u8]) -> u64 {
    fnv1a64_update(FNV_OFFSET, data)
}

fn u32le(bytes: &[u8], at: usize) -> Option<u32> {
    let raw = bytes.get(at..at.checked_add(4)?)?;
    Some(u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]]))
}

fn u64le(bytes: &[u8], at: usize) -> Option<u64> {
    let raw = bytes.get(at..at.checked_add(8)?)?;
    Some(u64::from_le_bytes([
        raw[0], raw[1], raw[2], raw[3], raw[4], raw[5], raw[6], raw[7],
    ]))
}

fn f64le(bytes: &[u8], at: usize) -> Option<f64> {
    Some(f64::from_bits(u64le(bytes, at)?))
}

fn f32le(bytes: &[u8], at: usize) -> Option<f32> {
    Some(f32::from_bits(u32le(bytes, at)?))
}

fn usize_of_u32(value: u32) -> usize {
    usize::try_from(value).unwrap_or(usize::MAX)
}

/// The embedded reference tables: `WordPiece` vocabulary, quantised
/// token vectors and scales, and the reference-corpus idf statistics
/// with their per-field average lengths and absent-term idf.
///
/// A `Model` is a zero-allocation view over the packed blob: loading
/// validates the 288-byte header only (bounds, lengths, header
/// checksum), and every lookup reads the section bytes in place —
/// vocabulary and reference terms by binary search over their offset
/// tables, idf/scales/vector rows at fixed widths. Nothing is parsed
/// or allocated at process start, which matters because every prompt
/// is a fresh process. Full section checksums are opt-in
/// ([`Model::validate_all`], for tests and a `--self-check` mode).
#[derive(Debug)]
pub struct Model<'a> {
    vocab_area: &'a [u8],
    vocab_offsets: &'a [u8],
    vocab_ids: &'a [u8],
    vocab_byid: &'a [u8],
    vocab_count: usize,
    ref_area: &'a [u8],
    ref_offsets: &'a [u8],
    ref_idf_bytes: &'a [u8],
    vec_scales: &'a [u8],
    vec_rows: &'a [u8],
    vocab_fnv: u64,
    vec_fnv: u64,
    scale_fnv: u64,
    ref_fnv: u64,
    idf_fnv: u64,
    dim: usize,
    n_vec_rows: usize,
    avg_name: f64,
    avg_desc: f64,
    avg_body: f64,
    absent: f64,
    #[allow(dead_code)]
    n_ref: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Field {
    Name,
    Desc,
    Body,
}

/// The embedded model blob, exposed so the index can derive its
/// version stamp from the exact bytes at compile time.
pub const EMBEDDED_BLOB: &[u8] = include_bytes!("../data/rankb.bin");

/// Unicode version of the folding/character-class tables
/// (`tables.rs`, generated by `tools/gen_fold.py` pinned to this
/// version): part of the index model-version derivation.
pub const UNICODE_VERSION: (u32, u32, u32) = tables::UNICODE_VERSION;

impl<'a> Model<'a> {
    /// Parses and validates a packed v2 blob header. Only the header
    /// is read: section bounds/lengths and its checksum are checked
    /// arithmetically, no section bytes are touched and nothing is
    /// allocated.
    ///
    /// # Errors
    /// Returns an error when the magic, version, header checksum,
    /// section bounds/lengths or parameters do not validate.
    #[allow(clippy::too_many_lines)] // one linear header validation
    pub fn from_blob(bytes: &'a [u8]) -> Result<Model<'a>> {
        let bad = || SemanticError::new("bad rankb blob");
        if bytes.len() < BLOB_HEADER_LEN || bytes.get(0..8) != Some(BLOB_MAGIC) {
            return Err(bad());
        }
        if u32le(bytes, 8) != Some(BLOB_VERSION)
            || u32le(bytes, 12) != Some(u32::try_from(BLOB_HEADER_LEN).unwrap_or(0))
        {
            return Err(bad());
        }
        let header_fnv = u64le(bytes, BLOB_HEADER_LEN - 8).ok_or_else(bad)?;
        if fnv1a64(&bytes[..BLOB_HEADER_LEN - 8]) != header_fnv {
            return Err(SemanticError::new("rankb header checksum mismatch"));
        }
        let vocab_count = usize_of_u32(u32le(bytes, 16).ok_or_else(bad)?);
        let n_vec_rows = usize_of_u32(u32le(bytes, 20).ok_or_else(bad)?);
        let dim = usize_of_u32(u32le(bytes, 24).ok_or_else(bad)?);
        let ref_count = usize_of_u32(u32le(bytes, 28).ok_or_else(bad)?);
        if vocab_count == 0
            || vocab_count > MAX_VOCAB
            || n_vec_rows == 0
            || n_vec_rows > MAX_VOCAB
            || dim == 0
            || dim > MAX_DIM
            || ref_count > MAX_REF_TERMS
        {
            return Err(bad());
        }
        let section = |at: usize| -> Result<(usize, usize)> {
            let off = u64le(bytes, at).ok_or_else(bad)?;
            let len = u64le(bytes, at + 8).ok_or_else(bad)?;
            let off = usize::try_from(off).map_err(|_| bad())?;
            let len = usize::try_from(len).map_err(|_| bad())?;
            let end = off.checked_add(len).ok_or_else(bad)?;
            if off < BLOB_HEADER_LEN || end > bytes.len() {
                return Err(bad());
            }
            Ok((off, len))
        };
        let (vocab_off, vocab_len) = section(32)?;
        let (vocab_offsets_off, vocab_offsets_len) = section(48)?;
        let (vocab_ids_off, vocab_ids_len) = section(64)?;
        let (vocab_byid_off, vocab_byid_len) = section(80)?;
        let (ref_off, ref_len) = section(96)?;
        let (ref_offsets_off, ref_offsets_len) = section(112)?;
        let (idf_off, idf_len) = section(128)?;
        let (scale_off, scale_len) = section(144)?;
        let (vec_off, vec_len) = section(160)?;
        let total_len = u64le(bytes, 176).ok_or_else(bad)?;
        if total_len != u64::try_from(bytes.len()).unwrap_or(u64::MAX) {
            return Err(bad());
        }
        let mut ranges = [
            (vocab_off, vocab_off + vocab_len),
            (vocab_offsets_off, vocab_offsets_off + vocab_offsets_len),
            (vocab_ids_off, vocab_ids_off + vocab_ids_len),
            (vocab_byid_off, vocab_byid_off + vocab_byid_len),
            (ref_off, ref_off + ref_len),
            (ref_offsets_off, ref_offsets_off + ref_offsets_len),
            (idf_off, idf_off + idf_len),
            (scale_off, scale_off + scale_len),
            (vec_off, vec_off + vec_len),
        ];
        ranges.sort_unstable();
        for pair in ranges.windows(2) {
            if pair[0].1 > pair[1].0 {
                return Err(bad());
            }
        }
        let mul4 = |count: usize| count.checked_mul(4);
        let expected_vec = n_vec_rows.checked_mul(dim).ok_or_else(bad)?;
        if vocab_offsets_len != mul4(vocab_count + 1).ok_or_else(bad)?
            || vocab_ids_len != mul4(vocab_count).ok_or_else(bad)?
            || vocab_byid_len != mul4(vocab_count).ok_or_else(bad)?
            || ref_offsets_len != mul4(ref_count + 1).ok_or_else(bad)?
            || idf_len != mul4(ref_count).ok_or_else(bad)?
            || scale_len != mul4(n_vec_rows).ok_or_else(bad)?
            || vec_len != expected_vec
        {
            return Err(bad());
        }
        let avg_name = f64le(bytes, 224).ok_or_else(bad)?;
        let avg_desc = f64le(bytes, 232).ok_or_else(bad)?;
        let avg_body = f64le(bytes, 240).ok_or_else(bad)?;
        let absent = f64le(bytes, 248).ok_or_else(bad)?;
        if !avg_name.is_finite()
            || !avg_desc.is_finite()
            || !avg_body.is_finite()
            || !absent.is_finite()
            || avg_name < 0.0
            || avg_desc < 0.0
            || avg_body < 0.0
        {
            return Err(bad());
        }
        let slice = |off: usize, len: usize| -> Result<&'a [u8]> {
            bytes.get(off..off + len).ok_or_else(bad)
        };
        Ok(Model {
            vocab_area: slice(vocab_off, vocab_len)?,
            vocab_offsets: slice(vocab_offsets_off, vocab_offsets_len)?,
            vocab_ids: slice(vocab_ids_off, vocab_ids_len)?,
            vocab_byid: slice(vocab_byid_off, vocab_byid_len)?,
            vocab_count,
            ref_area: slice(ref_off, ref_len)?,
            ref_offsets: slice(ref_offsets_off, ref_offsets_len)?,
            ref_idf_bytes: slice(idf_off, idf_len)?,
            vec_scales: slice(scale_off, scale_len)?,
            vec_rows: slice(vec_off, vec_len)?,
            vocab_fnv: u64le(bytes, 184).ok_or_else(bad)?,
            vec_fnv: u64le(bytes, 192).ok_or_else(bad)?,
            scale_fnv: u64le(bytes, 200).ok_or_else(bad)?,
            ref_fnv: u64le(bytes, 208).ok_or_else(bad)?,
            idf_fnv: u64le(bytes, 216).ok_or_else(bad)?,
            dim,
            n_vec_rows,
            avg_name,
            avg_desc,
            avg_body,
            absent,
            n_ref: u32le(bytes, 256).unwrap_or(0),
        })
    }

    /// The model embedded in this binary (`data/rankb.bin`), parsed
    /// once per process. `None` if the shipped blob's header does
    /// not validate.
    #[must_use]
    pub fn embedded() -> Option<&'static Model<'static>> {
        static EMBEDDED_MODEL: OnceLock<Option<Model<'static>>> = OnceLock::new();
        EMBEDDED_MODEL
            .get_or_init(|| Model::from_blob(EMBEDDED_BLOB).ok())
            .as_ref()
    }

    /// Validates the vector section checksum (touches every vector
    /// page; deliberately not done at load).
    ///
    /// # Errors
    /// Returns an error when the section checksum differs.
    pub fn validate_vectors(&self) -> Result<()> {
        if fnv1a64(self.vec_rows) != self.vec_fnv {
            return Err(SemanticError::new("rankb vector checksum mismatch"));
        }
        Ok(())
    }

    /// Validates every section checksum. This reads the whole blob;
    /// it exists for tests and a future `--self-check` mode, never
    /// for the per-prompt path.
    ///
    /// # Errors
    /// Returns an error on the first section whose checksum differs.
    pub fn validate_all(&self) -> Result<()> {
        let mut vocab_hash = fnv1a64(self.vocab_area);
        vocab_hash = fnv1a64_update(vocab_hash, self.vocab_offsets);
        vocab_hash = fnv1a64_update(vocab_hash, self.vocab_ids);
        vocab_hash = fnv1a64_update(vocab_hash, self.vocab_byid);
        if vocab_hash != self.vocab_fnv {
            return Err(SemanticError::new("rankb vocab checksum mismatch"));
        }
        let ref_hash = fnv1a64_update(fnv1a64(self.ref_area), self.ref_offsets);
        if ref_hash != self.ref_fnv {
            return Err(SemanticError::new("rankb ref checksum mismatch"));
        }
        if fnv1a64(self.ref_idf_bytes) != self.idf_fnv {
            return Err(SemanticError::new("rankb idf checksum mismatch"));
        }
        if fnv1a64(self.vec_scales) != self.scale_fnv {
            return Err(SemanticError::new("rankb scale checksum mismatch"));
        }
        self.validate_vectors()
    }

    /// Number of `WordPiece` tokens in the vocabulary.
    #[must_use]
    pub fn vocab_count(&self) -> usize {
        self.vocab_count
    }

    /// Vector row dimension.
    #[must_use]
    pub fn dim(&self) -> usize {
        self.dim
    }

    /// Number of token-vector rows (ids at or beyond this are dropped
    /// from vectors but still segment).
    #[must_use]
    pub fn n_vec_rows(&self) -> usize {
        self.n_vec_rows
    }

    fn offset_at(offsets: &[u8], pos: usize) -> Option<usize> {
        let value = u32le(offsets, pos.checked_mul(4)?)?;
        usize::try_from(value).ok()
    }

    fn sorted_bytes(area: &'a [u8], offsets: &[u8], pos: usize) -> Option<&'a [u8]> {
        let lo = Self::offset_at(offsets, pos)?;
        let hi = Self::offset_at(offsets, pos + 1)?;
        area.get(lo..hi)
    }

    /// The token with this vocabulary id, if any.
    #[must_use]
    pub fn token(&self, id: u32) -> Option<&'a str> {
        let at = usize::try_from(id).ok()?;
        if at >= self.vocab_count {
            return None;
        }
        let start = Self::offset_at(self.vocab_byid, at)?;
        // The by-id table gives the start offset; the end is the
        // next offset in sorted order, found by binary search.
        let mut lo = 0usize;
        let mut hi = self.vocab_count;
        let mut found = None;
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            match Self::offset_at(self.vocab_offsets, mid) {
                Some(value) if value < start => lo = mid + 1,
                Some(value) if value > start => hi = mid,
                Some(_) => {
                    found = Some(mid);
                    break;
                }
                None => return None,
            }
        }
        let bytes = Self::sorted_bytes(self.vocab_area, self.vocab_offsets, found?)?;
        std::str::from_utf8(bytes).ok()
    }

    /// The vocabulary id of `token`, if any (binary search over the
    /// sorted strings, in place).
    #[must_use]
    pub fn token_id(&self, token: &str) -> Option<u32> {
        let needle = token.as_bytes();
        let mut lo = 0usize;
        let mut hi = self.vocab_count;
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            match Self::sorted_bytes(self.vocab_area, self.vocab_offsets, mid)?.cmp(needle) {
                std::cmp::Ordering::Less => lo = mid + 1,
                std::cmp::Ordering::Greater => hi = mid,
                std::cmp::Ordering::Equal => return u32le(self.vocab_ids, mid * 4),
            }
        }
        None
    }

    fn avg_for(&self, field: Field) -> f64 {
        let avg = match field {
            Field::Name => self.avg_name,
            Field::Desc => self.avg_desc,
            Field::Body => self.avg_body,
        };
        if avg == 0.0 { 1.0 } else { avg }
    }

    /// Reference idf for `term` (the absent-term idf when unseen).
    #[must_use]
    pub fn ref_idf(&self, term: &str) -> f64 {
        let needle = term.as_bytes();
        let ref_count = self.ref_offsets.len() / 4 - 1;
        let mut lo = 0usize;
        let mut hi = ref_count;
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            let Some(bytes) = Self::sorted_bytes(self.ref_area, self.ref_offsets, mid) else {
                return self.absent;
            };
            match bytes.cmp(needle) {
                std::cmp::Ordering::Less => lo = mid + 1,
                std::cmp::Ordering::Greater => hi = mid,
                std::cmp::Ordering::Equal => {
                    return f32le(self.ref_idf_bytes, mid * 4).map_or(self.absent, f64::from);
                }
            }
        }
        self.absent
    }

    fn vec_scale(&self, id: usize) -> f64 {
        f32le(self.vec_scales, id * 4).map_or(0.0, f64::from)
    }

    fn vec_row(&self, id: usize) -> Option<&'a [u8]> {
        let start = id.checked_mul(self.dim)?;
        self.vec_rows.get(start..start.checked_add(self.dim)?)
    }
}

// ---------------------------------------------------------------------------
// Folding and character classes (`CPython` semantics, via generated tables)
// ---------------------------------------------------------------------------

fn py_isalpha(ch: char) -> bool {
    tables::in_ranges(ALPHA_RANGES, ch as u32)
}

fn py_isalnum(ch: char) -> bool {
    tables::in_ranges(ALNUM_RANGES, ch as u32)
}

fn py_isdigit(ch: char) -> bool {
    tables::in_ranges(DIGIT_RANGES, ch as u32)
}

fn py_isdecimal(ch: char) -> bool {
    tables::in_ranges(DECIMAL_RANGES, ch as u32)
}

fn py_isspace(ch: char) -> bool {
    tables::in_ranges(SPACE_RANGES, ch as u32)
}

fn is_word_char(ch: char) -> bool {
    ch == '_' || py_isalnum(ch)
}

fn is_case_ignorable(ch: char) -> bool {
    // The Unicode Case_Ignorable property (generated ranges), used
    // only for the final-sigma decision.
    tables::in_ranges(CASE_IGNORABLE_RANGES, ch as u32)
}

fn is_cased(ch: char) -> bool {
    ch.is_lowercase() || ch.is_uppercase()
}

fn final_sigma(chars: &[char], at: usize) -> bool {
    let mut j = at;
    let mut preceded = false;
    while j > 0 {
        j -= 1;
        if is_case_ignorable(chars[j]) {
            continue;
        }
        preceded = is_cased(chars[j]);
        break;
    }
    if !preceded {
        return false;
    }
    let mut k = at + 1;
    while k < chars.len() {
        if is_case_ignorable(chars[k]) {
            k += 1;
            continue;
        }
        return !is_cased(chars[k]);
    }
    true
}

fn push_folded(out: &mut String, ch: char) {
    let cp = ch as u32;
    if (0xAC00..=0xD7A3).contains(&cp) {
        // Algorithmic Hangul decomposition (NFKD canonical): L, V, T.
        let s_idx = cp - 0xAC00;
        let l = 0x1100 + s_idx / 588;
        let v = 0x1161 + (s_idx % 588) / 28;
        let t = 0x11A7 + s_idx % 28;
        for part in [l, v, t] {
            if part == 0x11A7 {
                continue;
            }
            if let Some(c) = char::from_u32(part) {
                out.push(c);
            }
        }
        return;
    }
    match tables::fold_entry(cp) {
        Some(folded) => out.push_str(folded),
        None => out.push(ch),
    }
}

/// Full fold: per-character Unicode lower-casing (with the final-sigma
/// context rule), then NFKD decomposition with combining marks
/// dropped — the reference `_fold`, without Unicode tables beyond
/// those generated in `semantic/tables.rs`.
#[must_use]
pub fn fold_text(text: &str) -> String {
    if text.is_ascii() {
        return text.to_ascii_lowercase();
    }
    let chars: Vec<char> = text.chars().collect();
    let mut out = String::with_capacity(text.len());
    for (i, &ch) in chars.iter().enumerate() {
        if ch == '\u{03A3}' {
            push_folded(
                &mut out,
                if final_sigma(&chars, i) {
                    '\u{03C2}'
                } else {
                    '\u{03C3}'
                },
            );
            continue;
        }
        for lowered in ch.to_lowercase() {
            push_folded(&mut out, lowered);
        }
    }
    out
}

fn is_stopword(token: &str) -> bool {
    matches!(
        token,
        "a" | "an"
            | "and"
            | "are"
            | "as"
            | "at"
            | "be"
            | "but"
            | "by"
            | "can"
            | "do"
            | "does"
            | "for"
            | "from"
            | "has"
            | "have"
            | "how"
            | "i"
            | "if"
            | "in"
            | "into"
            | "is"
            | "it"
            | "its"
            | "me"
            | "my"
            | "of"
            | "on"
            | "or"
            | "our"
            | "so"
            | "some"
            | "that"
            | "the"
            | "their"
            | "them"
            | "then"
            | "there"
            | "these"
            | "they"
            | "this"
            | "to"
            | "us"
            | "was"
            | "we"
            | "what"
            | "when"
            | "where"
            | "which"
            | "who"
            | "why"
            | "will"
            | "with"
            | "you"
            | "your"
            | "use"
            | "using"
            | "used"
            | "user"
            | "users"
            | "skill"
            | "skills"
            | "claude"
    )
}

/// The reference stemmer on an ASCII token: try `ing`, `ies` (→ `y`),
/// `ed`, `es`, `s` in order, stripping the first suffix that leaves at
/// least 3 chars; then drop a final `e` when more than 4 chars remain.
#[must_use]
pub fn stem_token(word: &str) -> String {
    let mut out = word.to_owned();
    for suffix in ["ing", "ies", "ed", "es", "s"] {
        if word.len() >= suffix.len() && word.ends_with(suffix) && word.len() - suffix.len() >= 3 {
            out.truncate(word.len() - suffix.len());
            if suffix == "ies" {
                out.push('y');
            }
            break;
        }
    }
    if out.len() > 4 && out.ends_with('e') {
        out.pop();
    }
    out
}

/// Word tokens exactly as the reference `toks`: fold, then maximal
/// `[a-z0-9][a-z0-9+#]*` matches plus each remaining non-ASCII char as
/// a single-char token; stopwords dropped (checked unstemmed); ASCII
/// tokens stemmed, non-ASCII singles passed through. Occurrences are
/// kept in order.
#[must_use]
pub fn word_tokens(text: &str) -> Vec<String> {
    let folded = fold_text(text);
    let mut out: Vec<String> = Vec::new();
    let push_word = |token: &str, out: &mut Vec<String>| {
        if !is_stopword(token) {
            out.push(stem_token(token));
        }
    };
    let mut word_start = None;
    for (offset, ch) in folded.char_indices() {
        if ch.is_ascii_lowercase()
            || ch.is_ascii_digit()
            || (matches!(ch, '+' | '#') && word_start.is_some())
        {
            word_start.get_or_insert(offset);
            continue;
        }
        if let Some(start) = word_start.take() {
            push_word(&folded[start..offset], &mut out);
        }
        if !ch.is_ascii() {
            // Stopwords are all ASCII; other scalars are single tokens.
            out.push(ch.to_string());
        }
    }
    if let Some(start) = word_start {
        push_word(&folded[start..], &mut out);
    }
    out
}

/// The 16 question words that can trigger the shape cue.
const QWORDS: &[&str] = &[
    "what", "how", "why", "when", "where", "which", "who", "should", "can", "could", "is", "are",
    "do", "does", "would", "will",
];

/// Action verbs (stemmed at first use) whose presence cancels the cue.
const ACTION_VERBS: &[&str] = &[
    "make",
    "build",
    "create",
    "write",
    "fix",
    "debug",
    "extract",
    "convert",
    "check",
    "review",
    "design",
    "draw",
    "generate",
    "implement",
    "add",
    "remove",
    "set",
    "put",
    "turn",
    "pull",
    "combine",
    "find",
    "look",
    "run",
    "open",
    "help",
    "show",
    "test",
    "deploy",
    "install",
    "update",
    "change",
    "rename",
    "move",
    "copy",
    "delete",
    "send",
    "get",
    "use",
    "apply",
    "validate",
    "summarise",
    "summarize",
    "explain",
    "analyse",
    "analyze",
    "describe",
    "list",
    "give",
    "tell",
];

fn action_stemmed() -> &'static HashSet<String> {
    static SET: OnceLock<HashSet<String>> = OnceLock::new();
    SET.get_or_init(|| ACTION_VERBS.iter().map(|v| stem_token(v)).collect())
}

/// Shape cue on the *original* prompt: 1.0 when the first `[a-z]+` run
/// of the lower-cased first 4000 chars is a question word and the
/// stemmed token set contains no action verb; else 0.0.
#[must_use]
pub fn shape_cue(prompt: &str) -> f64 {
    if prompt.is_empty() {
        return 0.0;
    }
    let mut first: Option<String> = None;
    let mut run = String::new();
    for ch in prompt
        .chars()
        .take(PROMPT_MAX_CHARS)
        .flat_map(char::to_lowercase)
    {
        if ch.is_ascii_lowercase() {
            run.push(ch);
        } else if !run.is_empty() {
            first = Some(std::mem::take(&mut run));
            break;
        }
    }
    let first = first.unwrap_or(run);
    if first.is_empty() || !QWORDS.contains(&first.as_str()) {
        return 0.0;
    }
    let actions = action_stemmed();
    if word_tokens(prompt).iter().any(|t| actions.contains(t)) {
        0.0
    } else {
        1.0
    }
}

// ---------------------------------------------------------------------------
// Request extraction (hand scans mirroring the reference regexes)
// ---------------------------------------------------------------------------

fn py_trim(text: &str) -> &str {
    text.trim_matches(py_isspace)
}

/// Python `str.splitlines()` slicing (no terminators kept).
fn py_lines(text: &str) -> Vec<&str> {
    let mut lines = Vec::new();
    let mut start = 0usize;
    let mut iter = text.char_indices().peekable();
    while let Some((at, ch)) = iter.next() {
        let boundary = matches!(
            ch,
            '\n' | '\r'
                | '\u{b}'
                | '\u{c}'
                | '\u{1c}'
                | '\u{1d}'
                | '\u{1e}'
                | '\u{85}'
                | '\u{2028}'
                | '\u{2029}'
        );
        if boundary {
            lines.push(&text[start..at]);
            let mut end = at + ch.len_utf8();
            if ch == '\r'
                && let Some(&(_, '\n')) = iter.peek()
            {
                iter.next();
                end += 1;
            }
            start = end;
        }
    }
    if start < text.len() {
        lines.push(&text[start..]);
    }
    lines
}

fn char_count(text: &str) -> usize {
    text.chars().count()
}

fn take_chars(text: &str, count: usize) -> &str {
    match text.char_indices().nth(count) {
        Some((at, _)) => &text[..at],
        None => text,
    }
}

fn last_chars(text: &str, count: usize) -> &str {
    let total = char_count(text);
    if total <= count {
        return text;
    }
    match text.char_indices().nth(total - count) {
        Some((at, _)) => &text[at..],
        None => text,
    }
}

fn ci_prefix(chars: &[char], at: usize, word: &str) -> bool {
    word.chars().enumerate().all(|(i, want)| {
        chars
            .get(at + i)
            .is_some_and(|got| got.eq_ignore_ascii_case(&want))
    })
}

fn starts_with_at(chars: &[char], at: usize, pat: &str) -> bool {
    pat.chars()
        .enumerate()
        .all(|(i, want)| chars.get(at + i) == Some(&want))
}

fn skip_spaces(chars: &[char], mut at: usize) -> usize {
    while at < chars.len() && py_isspace(chars[at]) {
        at += 1;
    }
    at
}

fn stack_line(chars: &[char]) -> bool {
    for word in [
        "traceback",
        "uncaught",
        "error:",
        "exception",
        "warning:",
        "info:",
        "debug:",
    ] {
        if ci_prefix(chars, 0, word) {
            return true;
        }
    }
    // file\s+"
    if ci_prefix(chars, 0, "file") {
        let after = skip_spaces(chars, 4);
        if after > 4 && chars.get(after) == Some(&'"') {
            return true;
        }
    }
    // \s*at\s+\S+\(  (chars are already stripped, but keep the scan general)
    {
        let start = skip_spaces(chars, 0);
        if ci_prefix(chars, start, "at") {
            let after = skip_spaces(chars, start + 2);
            if after > start + 2 {
                let run_end = {
                    let mut e = after;
                    while e < chars.len() && !py_isspace(chars[e]) {
                        e += 1;
                    }
                    e
                };
                if chars[after + 1..run_end].contains(&'(') {
                    return true;
                }
            }
        }
    }
    // step\s+\d+/
    if ci_prefix(chars, 0, "step") {
        let after = skip_spaces(chars, 4);
        if after > 4 {
            let mut e = after;
            while e < chars.len() && py_isdecimal(chars[e]) {
                e += 1;
            }
            if e > after && chars.get(e) == Some(&'/') {
                return true;
            }
        }
    }
    // \d{4}-\d{2}-\d{2} and \d{2}:\d{2}:\d{2}
    let digits = |at: usize, count: usize| -> bool {
        (0..count).all(|i| chars.get(at + i).is_some_and(|c| py_isdecimal(*c)))
    };
    if digits(0, 4)
        && chars.get(4) == Some(&'-')
        && digits(5, 2)
        && chars.get(7) == Some(&'-')
        && digits(8, 2)
    {
        return true;
    }
    if digits(0, 2)
        && chars.get(2) == Some(&':')
        && digits(3, 2)
        && chars.get(5) == Some(&':')
        && digits(6, 2)
    {
        return true;
    }
    false
}

fn count_subslice(chars: &[char], pat: &[char]) -> usize {
    if pat.is_empty() || chars.len() < pat.len() {
        return 0;
    }
    let mut count = 0usize;
    let mut i = 0usize;
    while i + pat.len() <= chars.len() {
        if &chars[i..i + pat.len()] == pat {
            count += 1;
            i += pat.len();
        } else {
            i += 1;
        }
    }
    count
}

/// `^[A-Z][A-Za-z]*(Error|Exception|Warning):`
fn error_named_line(s: &[char]) -> bool {
    if !s[0].is_ascii_uppercase() {
        return false;
    }
    let Some(colon) = s.iter().position(|&c| c == ':') else {
        return false;
    };
    let head = &s[..colon];
    let ends_word = |word: &str| -> bool {
        let pat: Vec<char> = word.chars().collect();
        head.len() >= pat.len() && head[head.len() - pat.len()..] == pat[..]
    };
    !head.is_empty()
        && head.iter().all(|&c| c.is_ascii_alphabetic())
        && (ends_word("Error") || ends_word("Exception") || ends_word("Warning"))
}

/// `\.py.{0,30}line\s+\d+`, `\.js:\d+`, `\.ts:\d+`, or `:\d+:\d+\s*$`.
fn traceback_reference(s: &[char]) -> bool {
    let has_py_line = (0..s.len().saturating_sub(2)).any(|i| {
        s[i] == '.' && s[i + 1] == 'p' && s[i + 2] == 'y' && {
            let from = i + 3;
            let to = (from + 30).min(s.len());
            (from..=to.min(s.len().saturating_sub(4))).any(|j| {
                starts_with_at(s, j, "line") && {
                    let after = skip_spaces(s, j + 4);
                    after > j + 4 && s.get(after).is_some_and(|c| py_isdecimal(*c))
                }
            })
        }
    });
    if has_py_line {
        return true;
    }
    for ext in [".js:", ".ts:"] {
        let pat: Vec<char> = ext.chars().collect();
        if (0..s.len().saturating_sub(pat.len() - 1)).any(|i| {
            starts_with_at(s, i, ext) && s.get(i + pat.len()).is_some_and(|c| py_isdecimal(*c))
        }) {
            return true;
        }
    }
    // `:\d+:\d+\s*$` scanned from the end
    let mut e = s.len();
    while e > 0 && py_isspace(s[e - 1]) {
        e -= 1;
    }
    let digits_back = |mut e: usize| -> usize {
        while e > 0 && py_isdecimal(s[e - 1]) {
            e -= 1;
        }
        e
    };
    let e = digits_back(e);
    if e < s.len() && e > 0 && s[e - 1] == ':' {
        let e2 = digits_back(e - 1);
        if e2 < e - 1 && e2 > 0 && s[e2 - 1] == ':' {
            return true;
        }
    }
    false
}

/// `^(GET|POST|PUT|PATCH|DELETE|HEAD)\s+\S+\s+\d{3}\b`
fn http_log_line(s: &[char]) -> bool {
    for method in ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"] {
        if !starts_with_at(s, 0, method) {
            continue;
        }
        let after = skip_spaces(s, method.len());
        if after == method.len() {
            continue;
        }
        let mut tok_end = after;
        while tok_end < s.len() && !py_isspace(s[tok_end]) {
            tok_end += 1;
        }
        if tok_end == after {
            continue;
        }
        let third = skip_spaces(s, tok_end);
        if third == tok_end {
            continue;
        }
        let d3 = (0..3).all(|i| s.get(third + i).is_some_and(|c| py_isdecimal(*c)));
        let boundary_ok = s.get(third + 3).is_none_or(|c| !is_word_char(*c));
        if d3 && boundary_ok {
            return true;
        }
    }
    false
}

/// Whether one (untrimmed) line is noise, exactly as the reference
/// `_line_is_noise`: classify on the first 500 chars of the stripped
/// line. Counts are at most 500, exactly representable in f64.
#[allow(clippy::cast_precision_loss)]
fn line_is_noise(line: &str) -> bool {
    let stripped = py_trim(line);
    let prefix: Vec<char> = take_chars(stripped, 500).chars().collect();
    if prefix.is_empty() {
        return true;
    }
    let s: &[char] = &prefix;
    if stack_line(s) {
        return true;
    }
    if error_named_line(s) {
        return true;
    }
    if traceback_reference(s) || http_log_line(s) {
        return true;
    }
    let total = s.len() as f64;
    let alpha = s.iter().filter(|&&c| py_isalpha(c)).count() as f64;
    let sym = s
        .iter()
        .filter(|&&c| !py_isalnum(c) && !py_isspace(c))
        .count() as f64;
    let digits = s.iter().filter(|&&c| py_isdigit(c)).count() as f64;
    if alpha / total < 0.55 {
        return true;
    }
    if sym / alpha.max(1.0) > 0.45 {
        return true;
    }
    if digits / total > 0.35 && alpha / total < 0.7 {
        return true;
    }
    let code_marks = count_subslice(s, &['{'])
        + count_subslice(s, &['}'])
        + count_subslice(s, &['(', ')'])
        + count_subslice(s, &['-', '>'])
        + count_subslice(s, &[':', ':'])
        + count_subslice(s, &['=', '>'])
        + count_subslice(s, &[';']);
    if code_marks >= 3 && alpha / total < 0.75 {
        return true;
    }
    // \b\w+\s*=(?!=) and any of ()[]{}*
    let has_assignment = (0..s.len()).any(|p| {
        s[p] == '=' && s.get(p + 1) != Some(&'=') && {
            let mut q = p;
            while q > 0 && py_isspace(s[q - 1]) {
                q -= 1;
            }
            q > 0 && is_word_char(s[q - 1])
        }
    });
    if has_assignment
        && s.iter()
            .any(|&c| matches!(c, '(' | ')' | '[' | ']' | '{' | '}' | '*'))
    {
        return true;
    }
    // \b\w+\([^)]*\)\s*(;|#|$) and alpha/total < 0.8
    let has_bare_call = {
        let mut found = false;
        let mut i = 0usize;
        while i < s.len() && !found {
            if is_word_char(s[i]) && (i == 0 || !is_word_char(s[i - 1])) {
                let mut j = i;
                while j < s.len() && is_word_char(s[j]) {
                    j += 1;
                }
                if j < s.len() && s[j] == '(' {
                    let mut k = j + 1;
                    while k < s.len() {
                        if s[k] == ')' {
                            let after = skip_spaces(s, k + 1);
                            if after >= s.len() || matches!(s[after], ';' | '#') {
                                found = true;
                                break;
                            }
                        }
                        k += 1;
                    }
                }
                i = j;
            } else {
                i += 1;
            }
        }
        found
    };
    if has_bare_call && alpha / total < 0.8 {
        return true;
    }
    let brackets = s
        .iter()
        .filter(|&&c| matches!(c, '(' | ')' | '[' | ']' | '{' | '}'))
        .count();
    brackets >= 4 && alpha / total < 0.8
}

/// Drops log/code/stack lines from a paste, keeping natural-language
/// lines. If almost nothing survives, falls back to the first+last 600
/// chars. Input is truncated to [`EXTRACT_MAX_CHARS`] chars first.
/// Character counts are at most (1M + 1200), exact in f64.
#[must_use]
pub fn extract_request(text: &str) -> String {
    extract_request_prefix(text, EXTRACT_MAX_CHARS)
}

/// Build only the prefix a caller consumes. Once it is full and enough
/// text has survived to rule out the fallback, later lines cannot change it.
#[allow(clippy::cast_precision_loss)]
fn extract_request_prefix(text: &str, limit: usize) -> String {
    let truncated = take_chars(text, EXTRACT_MAX_CHARS);
    let input_chars = char_count(truncated);
    let threshold = 40.0f64.max(0.15 * input_chars as f64);
    let mut prefix = String::new();
    let mut kept_chars = 0usize;
    for line in py_lines(truncated) {
        let stripped = py_trim(line);
        if stripped.is_empty() || line_is_noise(line) {
            continue;
        }
        if kept_chars > 0 {
            if kept_chars < limit {
                prefix.push('\n');
            }
            kept_chars += 1;
        }
        let line_chars = char_count(stripped);
        let remaining = limit.saturating_sub(kept_chars);
        if remaining >= line_chars {
            prefix.push_str(stripped);
        } else if remaining != 0 {
            prefix.push_str(take_chars(stripped, remaining));
        }
        kept_chars += line_chars;
        if kept_chars >= limit && kept_chars as f64 >= threshold {
            return prefix;
        }
    }
    if kept_chars as f64 >= threshold {
        return prefix;
    }
    if input_chars <= 1200 {
        return take_chars(truncated, limit).to_owned();
    }
    let mut fallback = String::with_capacity(1201);
    fallback.push_str(take_chars(truncated, 600));
    fallback.push('\n');
    fallback.push_str(last_chars(truncated, 600));
    take_chars(&fallback, limit).to_owned()
}

// ---------------------------------------------------------------------------
// `WordPiece` tokenisation (for vectors)
// ---------------------------------------------------------------------------

/// BERT basic tokens of the folded text: `[a-z0-9]+` runs, or any
/// single other non-whitespace char (CJK chars end up single, exactly
/// as the reference's space-insertion makes them).
#[must_use]
pub fn basic_tokens(text: &str) -> Vec<String> {
    let folded = fold_text(text);
    let mut out: Vec<String> = Vec::new();
    let mut run = String::new();
    for ch in folded.chars() {
        if ch.is_ascii_lowercase() || ch.is_ascii_digit() {
            run.push(ch);
            continue;
        }
        if !run.is_empty() {
            out.push(std::mem::take(&mut run));
        }
        if py_isspace(ch) {
            continue;
        }
        out.push(ch.to_string());
    }
    if !run.is_empty() {
        out.push(run);
    }
    out
}

fn unk_id(model: &Model<'_>) -> u32 {
    model.token_id("[UNK]").unwrap_or(1)
}

fn byte_offsets(word: &str) -> (Vec<char>, Vec<usize>) {
    let mut chars = Vec::new();
    let mut offsets = Vec::new();
    for (at, ch) in word.char_indices() {
        offsets.push(at);
        chars.push(ch);
    }
    offsets.push(word.len());
    (chars, offsets)
}

/// Greedy longest-match `WordPiece` ids for one basic token (the whole
/// token becomes `[UNK]` when some offset matches nothing, and
/// directly when longer than 100 chars).
fn wordpiece_ids(model: &Model<'_>, word: &str) -> Vec<u32> {
    let (chars, offsets) = byte_offsets(word);
    if chars.len() > 100 {
        return vec![unk_id(model)];
    }
    if let Some(id) = model.token_id(word) {
        return vec![id];
    }
    let slice = |from: usize, to: usize| &word[offsets[from]..offsets[to]];
    let mut ids = Vec::new();
    let mut start = 0usize;
    while start < chars.len() {
        let mut end = chars.len();
        let mut found: Option<u32> = None;
        while start < end {
            let piece = if start == 0 {
                slice(start, end).to_owned()
            } else {
                format!("##{}", slice(start, end))
            };
            if let Some(id) = model.token_id(&piece) {
                found = Some(id);
                break;
            }
            end -= 1;
        }
        match found {
            Some(id) => {
                ids.push(id);
                start = end;
            }
            None => return vec![unk_id(model)],
        }
    }
    ids
}

/// `WordPiece` ids kept for vectors: drops ids < 5 and ids at or beyond
/// the vector-row count, first [`VEC_MAX_TOKENS`] kept in order.
#[must_use]
pub fn vec_token_ids(model: &Model<'_>, text: &str) -> Vec<u32> {
    let mut ids: Vec<u32> = Vec::new();
    for token in basic_tokens(text) {
        for id in wordpiece_ids(model, &token) {
            if id >= 5 && (id as usize) < model.n_vec_rows {
                ids.push(id);
                if ids.len() >= VEC_MAX_TOKENS {
                    return ids;
                }
            }
        }
    }
    ids
}

// ---------------------------------------------------------------------------
// Build-time: capped counters, field weights, sections
// ---------------------------------------------------------------------------

/// One skill as the semantic builder needs it (name/description/body
/// are the integrator's scanned fields, in index order).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct SkillInput<'a> {
    pub name: &'a str,
    pub description: &'a str,
    pub body: &'a str,
}

fn apply_counter(
    counts: &mut BTreeMap<String, u32>,
    tokens: &[String],
    distinct_cap: Option<usize>,
    tf_cap: Option<u32>,
    token_cap: Option<usize>,
) {
    for (seen, token) in tokens.iter().enumerate() {
        if token_cap.is_some_and(|cap| seen >= cap) {
            break;
        }
        if let Some(count) = counts.get_mut(token) {
            if tf_cap.is_none_or(|cap| *count < cap) {
                *count += 1;
            }
        } else if distinct_cap.is_none_or(|cap| counts.len() < cap) {
            counts.insert(token.clone(), 1);
        }
    }
}

#[allow(clippy::cast_possible_truncation)]
fn quantise_weight(weight: f64) -> i16 {
    // Reference: int(round(w * 256)) packed as i16; values are < 16 in
    // magnitude for real tables, the clamp only guards overflow.
    (weight * WEIGHT_SCALE)
        .round_ties_even()
        .clamp(-32_768.0, 32_767.0) as i16
}

#[allow(clippy::cast_possible_truncation)]
fn quantise_row(values: &[f64]) -> (f32, Vec<i8>) {
    // Mirrors the reference NumPy path: values are cast to f32 first,
    // the per-row scale is float32 max|x|/127 (0 -> 1.0), and each
    // entry is round-half-to-even of the float32 quotient.
    let f32_values: Vec<f32> = values.iter().map(|&v| v as f32).collect();
    let maxabs = f32_values.iter().map(|v| v.abs()).fold(0.0f32, f32::max);
    let scale = if maxabs == 0.0 {
        1.0f32
    } else {
        maxabs / 127.0
    };
    let mut out = Vec::with_capacity(f32_values.len());
    for value in f32_values {
        let q = (value / scale).round_ties_even().clamp(-127.0, 127.0) as i8;
        out.push(q);
    }
    (scale, out)
}

/// One skill's quantised vector: mean of its description token rows
/// (name with dashes spaced when the description is blank),
/// L2-normalised, then quantised per row.
fn skill_vector(model: &Model<'_>, skill: &SkillInput<'_>) -> (f32, Vec<i8>) {
    let text_owned: String;
    let text: &str = if py_trim(skill.description).is_empty() {
        text_owned = skill.name.replace('-', " ");
        &text_owned
    } else {
        skill.description
    };
    let mut acc = vec![0.0f64; model.dim];
    for id in vec_token_ids(model, text) {
        let Some(row) = model.vec_row(id as usize) else {
            continue;
        };
        let scale = model.vec_scale(id as usize);
        for (j, &byte) in row.iter().enumerate() {
            acc[j] += f64::from(i8::from_le_bytes([byte])) * scale;
        }
    }
    let norm = acc.iter().map(|v| v * v).sum::<f64>().sqrt();
    if norm > 0.0 {
        for value in &mut acc {
            *value /= norm;
        }
    }
    quantise_row(&acc)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SkillEntry {
    bytes: Vec<u8>,
}

impl SkillEntry {
    /// The serialised entry bytes.
    #[must_use]
    pub fn as_bytes(&self) -> &[u8] {
        &self.bytes
    }

    /// Zero-allocation structural validation of serialised entry
    /// bytes: exactly the checks [`parse_entry`] performs (bounds,
    /// sorted UTF-8 terms, finite scale, exact end), without
    /// building the term list. Used at index load/write time so a
    /// damaged payload rejects the whole file instead of being
    /// silently skipped at ranking time.
    #[must_use]
    pub fn validate_entry_bytes(bytes: &[u8]) -> bool {
        walk_validated_entry(bytes, |_| true)
    }

    /// Validates and wraps serialised entry bytes (e.g. read back
    /// from a per-skill cache). Every length is bounds-checked.
    ///
    /// # Errors
    /// Returns an error on truncation, trailing bytes, non-UTF-8 or
    /// unsorted terms, or an out-of-range dimension.
    pub fn from_bytes(bytes: &[u8]) -> Result<SkillEntry> {
        parse_entry(bytes)?;
        Ok(SkillEntry {
            bytes: bytes.to_vec(),
        })
    }

    /// Byte length of the serialised entry.
    #[must_use]
    pub fn len(&self) -> usize {
        self.bytes.len()
    }

    /// True when the entry holds no bytes (never for entries built
    /// by [`build_skill`]; kept for cache-slot symmetry).
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.bytes.is_empty()
    }
}

/// Zero-allocation structural validation of v2 entry bytes that also
/// visits each sorted term once. The checks are exactly those of
/// `parse_entry`/`validate_entry_bytes`: bounds, non-empty strictly
/// ascending UTF-8 terms, finite scale and exact end.
pub(crate) fn walk_validated_entry<'a>(
    bytes: &'a [u8],
    mut visit: impl FnMut(&'a [u8]) -> bool,
) -> bool {
    let Some(dim_raw) = bytes.get(0..4) else {
        return false;
    };
    let Some(count_raw) = bytes.get(4..8) else {
        return false;
    };
    let dim = usize_of_u32(u32::from_le_bytes(dim_raw.try_into().unwrap_or_default()));
    let term_count = usize_of_u32(u32::from_le_bytes(count_raw.try_into().unwrap_or_default()));
    if dim == 0 || dim > MAX_DIM || term_count > bytes.len().saturating_sub(8) / 11 {
        return false;
    }
    let mut pos = 8usize;
    let mut previous: Option<&[u8]> = None;
    for _ in 0..term_count {
        let Some(len_end) = pos.checked_add(4) else {
            return false;
        };
        let Some(len_raw) = bytes.get(pos..len_end) else {
            return false;
        };
        let len = usize_of_u32(u32::from_le_bytes(len_raw.try_into().unwrap_or_default()));
        pos = len_end;
        if len == 0 {
            return false;
        }
        let Some(term_end) = pos.checked_add(len) else {
            return false;
        };
        let Some(raw) = bytes.get(pos..term_end) else {
            return false;
        };
        pos = term_end;
        if previous.is_some_and(|prev| prev >= raw) {
            return false;
        }
        previous = Some(raw);
        if !raw.is_ascii() && std::str::from_utf8(raw).is_err() {
            return false;
        }
        pos = match pos.checked_add(6) {
            Some(next) if next <= bytes.len() => next,
            _ => return false,
        };
        if !visit(raw) {
            return false;
        }
    }
    let Some(scale_end) = pos.checked_add(4) else {
        return false;
    };
    let Some(scale_raw) = bytes.get(pos..scale_end) else {
        return false;
    };
    let scale = f32::from_bits(u32::from_le_bytes(scale_raw.try_into().unwrap_or_default()));
    if !scale.is_finite() {
        return false;
    }
    match pos.checked_add(4).and_then(|p| p.checked_add(dim)) {
        Some(end) => end == bytes.len(),
        None => false,
    }
}

/// Borrowed view of the shared sorted term dictionary in a compact
/// index. Term offsets point just past each term's 4-byte length
/// prefix inside the index file bytes, so lookups borrow without
/// copying or re-allocating.
#[derive(Clone, Copy, Debug)]
pub struct CompactDictionary<'a> {
    bytes: &'a [u8],
    term_offsets: &'a [u32],
    sorted_ids: &'a [u32],
    id_width: usize,
}

impl<'a> CompactDictionary<'a> {
    #[must_use]
    pub fn new(
        bytes: &'a [u8],
        term_offsets: &'a [u32],
        sorted_ids: &'a [u32],
        id_width: usize,
    ) -> CompactDictionary<'a> {
        CompactDictionary {
            bytes,
            term_offsets,
            sorted_ids,
            id_width,
        }
    }

    #[must_use]
    pub fn len(&self) -> usize {
        self.term_offsets.len()
    }

    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.term_offsets.is_empty()
    }

    /// Width in bytes of a term ID stored in entry rows (2 or 4).
    #[must_use]
    pub fn id_width(&self) -> usize {
        self.id_width
    }

    /// Byte length of the term for `id`, read from its 4-byte length
    /// prefix without slicing the term bytes.
    #[must_use]
    pub fn term_len(&self, id: usize) -> Option<usize> {
        let start = usize::try_from(*self.term_offsets.get(id)?).ok()?;
        let len_end = start.checked_sub(4)?;
        let len_raw = self.bytes.get(len_end..start)?;
        Some(usize_of_u32(u32::from_le_bytes([
            len_raw[0], len_raw[1], len_raw[2], len_raw[3],
        ])))
    }

    /// The term bytes for `id`, borrowed from the index buffer.
    #[must_use]
    pub fn term(&self, id: usize) -> Option<&'a [u8]> {
        let start = usize::try_from(*self.term_offsets.get(id)?).ok()?;
        let len = self.term_len(id)?;
        self.bytes.get(start..start.checked_add(len)?)
    }

    /// Binary-searches the stored byte-sorted permutation for `term`,
    /// returning its stable dictionary ID.
    #[must_use]
    pub fn lookup(&self, term: &[u8]) -> Option<u32> {
        let mut lo = 0usize;
        let mut hi = self.sorted_ids.len();
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            let id = *self.sorted_ids.get(mid)?;
            let word = self.term(usize::try_from(id).ok()?)?;
            match word.cmp(term) {
                std::cmp::Ordering::Less => lo = mid + 1,
                std::cmp::Ordering::Greater => hi = mid,
                std::cmp::Ordering::Equal => return Some(id),
            }
        }
        None
    }
}

/// Reads one fixed-width term ID from a compact row at `at`.
fn compact_id_at(bytes: &[u8], at: usize, width: usize) -> Option<usize> {
    match width {
        2 => {
            let raw = bytes.get(at..at.checked_add(2)?)?;
            Some(usize::from(u16::from_le_bytes([raw[0], raw[1]])))
        }
        4 => {
            let raw = bytes.get(at..at.checked_add(4)?)?;
            Some(usize_of_u32(u32::from_le_bytes([
                raw[0], raw[1], raw[2], raw[3],
            ])))
        }
        _ => None,
    }
}

/// Structural validation of one compact entry row: dimension, exact
/// length, strictly ascending in-range term IDs, and finite scale.
/// Returns the canonical v2 payload byte length this row expands to
/// (`12 + dim + sum(10 + dictionary term length)`), checked for
/// arithmetic overflow; `None` when invalid. Callers enforce the
/// expanded length against the v2 per-payload cap before any
/// allocation.
#[must_use]
pub fn validate_compact_entry_bytes(
    bytes: &[u8],
    dictionary: CompactDictionary<'_>,
) -> Option<usize> {
    let id_width = dictionary.id_width();
    if !matches!(id_width, 2 | 4) || bytes.len() < 8 {
        return None;
    }
    let dim = usize_of_u32(u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]));
    let term_count = usize_of_u32(u32::from_le_bytes([bytes[4], bytes[5], bytes[6], bytes[7]]));
    if dim == 0 || dim > MAX_DIM {
        return None;
    }
    let stride = id_width.checked_add(6)?;
    let terms_len = term_count.checked_mul(stride)?;
    let terms_end = 8usize.checked_add(terms_len)?;
    let scale_end = terms_end.checked_add(4)?;
    let expected = scale_end.checked_add(dim)?;
    if expected != bytes.len() {
        return None;
    }
    let mut decoded_len = 12usize.checked_add(dim)?;
    let mut pos = 8usize;
    let mut previous: Option<usize> = None;
    for _ in 0..term_count {
        let id = compact_id_at(bytes, pos, id_width)?;
        if id >= dictionary.len() || previous.is_some_and(|prior| prior >= id) {
            return None;
        }
        previous = Some(id);
        let term_len = dictionary.term_len(id)?;
        decoded_len = decoded_len.checked_add(10)?.checked_add(term_len)?;
        pos += stride;
    }
    let mut scale_raw = [0u8; 4];
    scale_raw.copy_from_slice(&bytes[terms_end..scale_end]);
    if !f32::from_bits(u32::from_le_bytes(scale_raw)).is_finite() {
        return None;
    }
    Some(decoded_len)
}

/// Per-skill weights: term → (name, desc, body) i16 weights.
type SkillWeights = BTreeMap<String, (i16, i16, i16)>;

/// A parsed entry: (terms, vector scale, vector row, dim).
type ParsedEntry<'a> = (Vec<(String, (i16, i16, i16))>, f32, &'a [u8], usize);

/// The per-skill core both paths share: capped field counters →
/// quantised field weights, plus the description vector. Nothing
/// here reads any other skill.
fn compute_skill(
    model: &Model<'_>,
    skill: &SkillInput<'_>,
    idf_cache: &mut std::collections::HashMap<String, f64>,
) -> (SkillWeights, (f32, Vec<i8>)) {
    let name_counter = {
        let mut c = BTreeMap::new();
        apply_counter(&mut c, &word_tokens(skill.name), None, None, None);
        c
    };
    let desc_counter = {
        let mut c = BTreeMap::new();
        apply_counter(
            &mut c,
            &word_tokens(skill.description),
            Some(DESC_MAX_DISTINCT),
            Some(DESC_TF_CAP),
            None,
        );
        c
    };
    let body_counter = {
        let mut c = BTreeMap::new();
        apply_counter(
            &mut c,
            &word_tokens(skill.body),
            None,
            Some(BODY_TF_CAP),
            Some(BODY_MAX_TOKENS),
        );
        c
    };
    let doc_lens = (
        name_counter.values().sum::<u32>(),
        desc_counter.values().sum::<u32>(),
        body_counter.values().sum::<u32>(),
    );
    let mut field_weight = |field: Field, counter: &BTreeMap<String, u32>, term: &str| -> i16 {
        match counter.get(term) {
            Some(&tf) => {
                let avg = model.avg_for(field);
                let doc_len = match field {
                    Field::Name => doc_lens.0,
                    Field::Desc => doc_lens.1,
                    Field::Body => doc_lens.2,
                };
                let idf = if let Some(&value) = idf_cache.get(term) {
                    value
                } else {
                    let value = model.ref_idf(term);
                    idf_cache.insert(term.to_owned(), value);
                    value
                };
                let denom_base = BM25_K1 * ((1.0 - BM25_B) + BM25_B * f64::from(doc_len) / avg);
                let tf = f64::from(tf);
                let weight = idf * tf * (BM25_K1 + 1.0) / (tf + denom_base);
                quantise_weight(weight)
            }
            None => 0,
        }
    };
    let mut touched: BTreeSet<&str> = BTreeSet::new();
    for term in name_counter.keys() {
        touched.insert(term.as_str());
    }
    for term in desc_counter.keys() {
        touched.insert(term.as_str());
    }
    for term in body_counter.keys() {
        touched.insert(term.as_str());
    }
    let mut weights: BTreeMap<String, (i16, i16, i16)> = BTreeMap::new();
    for term in touched {
        weights.insert(
            term.to_owned(),
            (
                field_weight(Field::Name, &name_counter, term),
                field_weight(Field::Desc, &desc_counter, term),
                field_weight(Field::Body, &body_counter, term),
            ),
        );
    }
    let vector = skill_vector(model, skill);
    (weights, vector)
}

/// Freshly built per-skill semantic terms/vector before serialising.
/// Internal cold/incremental builds can encode compact rows directly
/// from these lists without constructing and re-parsing canonical v2
/// payload bytes.
#[derive(Debug, Clone)]
pub(crate) struct SkillParts {
    pub(crate) dim: usize,
    /// All term bytes packed into one buffer per skill, in term
    /// (= canonical/byte) order. Keeping the bytes contiguous avoids
    /// retaining one heap String per term until the writer runs.
    term_bytes: Vec<u8>,
    /// (offset into term_bytes, byte length, [name, desc, body] weights).
    terms: Vec<(u32, u32, [i16; 3])>,
    pub(crate) scale: f32,
    pub(crate) vector: Vec<i8>,
}

impl SkillParts {
    pub(crate) fn term_count(&self) -> usize {
        self.terms.len()
    }

    pub(crate) fn iter_terms(&self) -> impl Iterator<Item = Option<(&[u8], [i16; 3])>> + '_ {
        self.terms.iter().map(|&(offset, len, weights)| {
            let start = usize::try_from(offset).ok()?;
            let len = usize::try_from(len).ok()?;
            let end = start.checked_add(len)?;
            self.term_bytes.get(start..end).map(|raw| (raw, weights))
        })
    }

    /// Canonical v2 payload length for these parts. The packed term
    /// bytes cover every span contiguously, so this is O(1) instead of
    /// re-walking every term after `build_skill_parts`.
    pub(crate) fn canonical_len(&self) -> Option<usize> {
        12usize
            .checked_add(self.dim)?
            .checked_add(self.terms.len().checked_mul(10)?)?
            .checked_add(self.term_bytes.len())
    }

    /// Binary v2 payload bytes (used only for the rare v2 fallback).
    pub(crate) fn to_v2_bytes(&self) -> Option<Vec<u8>> {
        let len = self.canonical_len()?;
        if len > crate::index::MAX_PAYLOAD {
            return None;
        }
        let mut out = Vec::new();
        out.try_reserve_exact(len).ok()?;
        out.extend_from_slice(&u32::try_from(self.dim).ok()?.to_le_bytes());
        out.extend_from_slice(&u32::try_from(self.term_count()).ok()?.to_le_bytes());
        for term in self.iter_terms() {
            let (raw, weights) = term?;
            out.extend_from_slice(&u32::try_from(raw.len()).ok()?.to_le_bytes());
            out.extend_from_slice(raw);
            for weight in weights {
                out.extend_from_slice(&weight.to_le_bytes());
            }
        }
        out.extend_from_slice(&self.scale.to_le_bytes());
        for &value in &self.vector {
            out.push(value.to_le_bytes()[0]);
        }
        if out.len() != len {
            return None;
        }
        Some(out)
    }
}

/// Builds the per-skill semantic terms/vector/scale without serialising
/// v2 payload bytes. Deterministic for equal inputs.
pub(crate) fn build_skill_parts(
    model: &Model<'_>,
    name: &str,
    description: &str,
    body: &str,
) -> Result<SkillParts> {
    let skill = SkillInput {
        name,
        description,
        body,
    };
    let mut idf_cache = std::collections::HashMap::new();
    let (weights, (scale, vector)) = compute_skill(model, &skill, &mut idf_cache);
    if model.dim == 0 || model.dim > MAX_DIM || vector.len() != model.dim || !scale.is_finite() {
        return Err(SemanticError::new("skill entry out of range"));
    }
    let mut total_bytes = 0usize;
    for term in weights.keys() {
        total_bytes = total_bytes.saturating_add(term.len());
    }
    let mut term_bytes: Vec<u8> = Vec::with_capacity(total_bytes);
    let mut terms: Vec<(u32, u32, [i16; 3])> = Vec::with_capacity(weights.len());
    for (term, (wn, wd, wb)) in weights {
        let raw = term.as_bytes();
        let offset = u32::try_from(term_bytes.len())
            .map_err(|_| SemanticError::new("skill entry out of range"))?;
        let len =
            u32::try_from(raw.len()).map_err(|_| SemanticError::new("skill entry out of range"))?;
        term_bytes.extend_from_slice(raw);
        terms.push((offset, len, [wn, wd, wb]));
        // `term` (the heap String from compute_skill's weights map) is
        // dropped here, inside the same worker thread that built it.
    }
    Ok(SkillParts {
        dim: model.dim,
        term_bytes,
        terms,
        scale,
        vector,
    })
}

/// Builds one skill's [`SkillEntry`] from its name, description and
/// body alone. Deterministic: equal inputs give equal bytes.
///
/// # Errors
/// Returns an error when a term or the entry does not fit the
/// serialised field widths.
pub fn build_skill(
    model: &Model<'_>,
    name: &str,
    description: &str,
    body: &str,
) -> Result<SkillEntry> {
    let bad = || SemanticError::new("skill entry out of range");
    let parts = build_skill_parts(model, name, description, body)?;
    let bytes = parts.to_v2_bytes().ok_or_else(bad)?;
    Ok(SkillEntry { bytes })
}

struct Reader<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(bytes: &'a [u8]) -> Reader<'a> {
        Reader { bytes, pos: 0 }
    }

    fn take(&mut self, count: usize) -> Result<&'a [u8]> {
        let end = self
            .pos
            .checked_add(count)
            .ok_or_else(|| SemanticError::new("entry length overflow"))?;
        let out = self
            .bytes
            .get(self.pos..end)
            .ok_or_else(|| SemanticError::new("truncated entry"))?;
        self.pos = end;
        Ok(out)
    }

    fn u32le(&mut self) -> Result<u32> {
        let raw = self.take(4)?;
        Ok(u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]]))
    }

    fn i16le(&mut self) -> Result<i16> {
        Ok(i16::from_le_bytes(
            self.take(2)?.try_into().unwrap_or([0; 2]),
        ))
    }

    fn done(&self) -> Result<()> {
        if self.pos != self.bytes.len() {
            return Err(SemanticError::new("trailing bytes in entry"));
        }
        Ok(())
    }

    fn remaining(&self) -> usize {
        self.bytes.len() - self.pos
    }
}

/// Parses one entry into (terms, vector scale, vector row, dim).
/// Bounds-checked; terms must be strictly ascending.
fn parse_entry(bytes: &[u8]) -> Result<ParsedEntry<'_>> {
    let bad = || SemanticError::new("bad skill entry");
    let mut reader = Reader::new(bytes);
    let dim = usize_of_u32(reader.u32le()?);
    let term_count = usize_of_u32(reader.u32le()?);
    if dim == 0 || dim > MAX_DIM || term_count > reader.remaining() / 11 {
        return Err(bad());
    }
    let mut terms: Vec<(String, (i16, i16, i16))> = Vec::new();
    let mut previous: Option<&[u8]> = None;
    for _ in 0..term_count {
        let len = reader.u32le()? as usize;
        if len == 0 {
            return Err(bad());
        }
        let raw = reader.take(len)?;
        if previous.is_some_and(|prev| prev >= raw) {
            return Err(bad());
        }
        previous = Some(raw);
        let word = std::str::from_utf8(raw).map_err(|_| bad())?;
        let wn = reader.i16le()?;
        let wd = reader.i16le()?;
        let wb = reader.i16le()?;
        terms.push((word.to_owned(), (wn, wd, wb)));
    }
    let scale_raw = reader.take(4)?;
    let scale = f32::from_bits(u32::from_le_bytes([
        scale_raw[0],
        scale_raw[1],
        scale_raw[2],
        scale_raw[3],
    ]));
    if !scale.is_finite() {
        return Err(bad());
    }
    let row = reader.take(dim)?;
    reader.done()?;
    Ok((terms, scale, row, dim))
}

pub struct ScoredSemantic {
    /// Index into the caller's skill list (index order).
    pub skill_id: usize,
    /// Rank score: `combo + 180 * cosine`.
    pub score: f64,
    /// Name+desc+body BM25 sum.
    pub bm25_combo: f64,
    /// Description-field BM25 (the only field the fire rule reads).
    pub bm25_desc: f64,
    /// Cosine of prompt and skill vectors.
    pub cosine: f64,
    /// `bm25_desc + 50 * cosine - 5 * shape_cue`.
    pub fire: f64,
}

/// The normalised mean prompt vector (all zeros when no token maps
/// to a vector row), summed per distinct id in first-occurrence order.
fn prompt_vector(model: &Model<'_>, text: &str) -> Vec<f64> {
    let mut prompt_vec = vec![0.0f64; model.dim];
    let ids = vec_token_ids(model, text);
    if ids.is_empty() {
        return prompt_vec;
    }
    let mut counts: Vec<(u32, u32)> = Vec::new();
    for &id in &ids {
        match counts.iter_mut().find(|(seen_id, _)| *seen_id == id) {
            Some((_, count)) => *count += 1,
            None => counts.push((id, 1)),
        }
    }
    for (id, count) in counts {
        let Some(row) = model.vec_row(id as usize) else {
            continue;
        };
        let scale = model.vec_scale(id as usize) * f64::from(count);
        for (j, &byte) in row.iter().enumerate() {
            prompt_vec[j] += f64::from(i8::from_le_bytes([byte])) * scale;
        }
    }
    let norm = prompt_vec.iter().map(|v| v * v).sum::<f64>().sqrt();
    if norm > 0.0 {
        for value in &mut prompt_vec {
            *value /= norm;
        }
    }
    prompt_vec
}

// ---------------------------------------------------------------------------
// Lazy per-prompt ranking over per-skill entry payloads
// ---------------------------------------------------------------------------
//
// The lazy ranker reads per-skill entry payloads in place: no global
// term/posting merge, no copied vectors, no per-entry allocation on the
// prompt path. The floating-point order is exactly the reference's: BM25
// additions per doc happen in distinct-query-term order (matched terms
// are applied in query order after one scan of the entry), the prompt
// vector is the shared `prompt_vector`, cosine sums ascend over j with
// the same expression, and combo/score/fire use the same formulas.

/// Ranks every skill for `prompt` over per-skill entry payloads
/// (in index order), best first,
/// with the exact accumulation order of the reference ranker. Skills
/// whose entry is missing or malformed internals score zero rather
/// than failing the whole ranking (on payloads that passed load-time
/// validation, only hostile-built entries can do that).
///
/// # Errors
/// Returns an error when `names` does not match the skill count.
// Mirrors the reference step for step; splitting it would risk the
// accumulation order this code exists to preserve.
#[allow(clippy::too_many_lines)]
pub fn rank_lazy_with_deadline(
    model: &Model<'_>,
    entries: &[&[u8]],
    names: &[&str],
    prompt: &str,
    deadline: Option<crate::Deadline>,
) -> Result<Vec<ScoredSemantic>> {
    if names.len() != entries.len() {
        return Err(SemanticError::new("names length != skill count"));
    }
    let n = entries.len();
    let shape = shape_cue(prompt);
    if n == 0 {
        return Ok(Vec::new());
    }
    // Cap at the reference extraction limit before extracting: the
    // reference truncates its input to EXTRACT_MAX_CHARS inside
    // extraction. The shape cue above is computed on the FULL
    // prompt, because the reference scans the whole prompt for
    // action verbs (only its first-word test reads 4,000 chars).
    let extracted = extract_request_prefix(prompt, PROMPT_MAX_CHARS);
    let text = extracted.as_str();

    // Distinct query terms in first-occurrence order (as the reference).
    let mut seen: HashSet<String> = HashSet::new();
    let mut distinct: Vec<String> = Vec::new();
    for token in word_tokens(text) {
        if seen.insert(token.clone()) {
            distinct.push(token);
            if distinct.len() >= MAX_QUERY_TERMS {
                break;
            }
        }
    }
    // Query terms sorted by bytes for a two-pointer merge against
    // each entry's sorted terms (no hashing on the prompt path).
    let mut sorted_query: Vec<(usize, &[u8])> = distinct
        .iter()
        .enumerate()
        .map(|(i, term)| (i, term.as_bytes()))
        .collect();
    sorted_query.sort_by_key(|(_, term)| *term);

    let mut bm_name = vec![0.0f64; n];
    let mut bm_desc = vec![0.0f64; n];
    let mut bm_body = vec![0.0f64; n];

    // Per skill: one scan of the entry's sorted terms, collecting the
    // query matches, then applying them in query-term order so each
    // accumulator sees additions in exactly the reference order.
    let mut matched: Vec<(usize, (i16, i16, i16))> = Vec::new();
    for doc in 0..n {
        if deadline.is_some_and(|d| d.expired()) {
            break;
        }
        let Some(entry) = entries.get(doc).copied() else {
            continue;
        };
        matched.clear();
        let Some((header, mut rest)) = entry.split_first_chunk::<8>() else {
            continue;
        };
        let mut remaining =
            u32::from_le_bytes([header[4], header[5], header[6], header[7]]) as usize;
        let mut ok = true;
        let mut pending = sorted_query.as_slice();
        while remaining > 0 && !pending.is_empty() {
            let Some((len_raw, after_len)) = rest.split_first_chunk::<4>() else {
                ok = false;
                break;
            };
            let term_len = u32::from_le_bytes(*len_raw) as usize;
            let Some((term, after_term)) = after_len.split_at_checked(term_len) else {
                ok = false;
                break;
            };
            let Some((weights, after_weights)) = after_term.split_first_chunk::<6>() else {
                ok = false;
                break;
            };
            rest = after_weights;
            while let Some((&(qi, query_term), tail)) = pending.split_first() {
                let order = match (query_term.first(), term.first()) {
                    (Some(q), Some(t)) if q != t => q.cmp(t),
                    _ => query_term.cmp(term),
                };
                match order {
                    std::cmp::Ordering::Less => pending = tail,
                    std::cmp::Ordering::Equal => {
                        matched.push((
                            qi,
                            (
                                i16::from_le_bytes([weights[0], weights[1]]),
                                i16::from_le_bytes([weights[2], weights[3]]),
                                i16::from_le_bytes([weights[4], weights[5]]),
                            ),
                        ));
                        break;
                    }
                    std::cmp::Ordering::Greater => break,
                }
            }
            remaining -= 1;
        }
        // Later terms cannot match, but truncation must still discard
        // this document's BM25 matches, as it did in the full scan.
        if ok {
            for _ in 0..remaining {
                let Some((len_raw, after_len)) = rest.split_first_chunk::<4>() else {
                    ok = false;
                    break;
                };
                let term_len = u32::from_le_bytes(*len_raw) as usize;
                let Some(after) = term_len.checked_add(6).and_then(|end| after_len.get(end..))
                else {
                    ok = false;
                    break;
                };
                rest = after;
            }
        }
        if !ok {
            continue;
        }
        matched.sort_by_key(|(qi, _)| *qi);
        for &(_, (wn, wd, wb)) in &matched {
            bm_name[doc] += f64::from(wn) / WEIGHT_SCALE;
            bm_desc[doc] += f64::from(wd) / WEIGHT_SCALE;
            bm_body[doc] += f64::from(wb) / WEIGHT_SCALE;
        }
    }

    // Prompt vector (shared form).
    let prompt_vec = prompt_vector(model, text);
    let has_prompt_vec = prompt_vec.iter().any(|&v| v != 0.0);

    let mut cosines = vec![0.0f64; n];
    if has_prompt_vec {
        for (doc, slot) in cosines.iter_mut().enumerate() {
            if deadline.is_some_and(|d| d.expired()) {
                break;
            }
            let Some(entry) = entries.get(doc).copied() else {
                continue;
            };
            let Some(dim_raw) = entry.get(..4) else {
                continue;
            };
            let dim = u32::from_le_bytes([dim_raw[0], dim_raw[1], dim_raw[2], dim_raw[3]]) as usize;
            if dim != model.dim || entry.len() < dim + 4 {
                continue;
            }
            let row_start = entry.len() - dim;
            let Some(scale_raw) = entry.get(row_start - 4..row_start) else {
                continue;
            };
            let scale = f64::from(f32::from_le_bytes([
                scale_raw[0],
                scale_raw[1],
                scale_raw[2],
                scale_raw[3],
            ]));
            if !scale.is_finite() {
                continue;
            }
            let mut dot = 0.0f64;
            for (j, &byte) in entry[row_start..].iter().enumerate() {
                let skill_value = f64::from(i8::from_le_bytes([byte])) * scale;
                dot += prompt_vec[j] * skill_value;
            }
            *slot = dot;
        }
    }

    let mut scored: Vec<ScoredSemantic> = Vec::with_capacity(n);
    for doc in 0..n {
        let combo = (bm_name[doc] + bm_desc[doc]) + bm_body[doc];
        let score = combo + VEC_ALPHA * cosines[doc];
        let fire = bm_desc[doc] + FIRE_COS * cosines[doc] - FIRE_SHAPE_PENALTY * shape;
        scored.push(ScoredSemantic {
            skill_id: doc,
            score,
            bm25_combo: combo,
            bm25_desc: bm_desc[doc],
            cosine: cosines[doc],
            fire,
        });
    }
    scored.sort_by(|a, b| {
        b.score
            .partial_cmp(&a.score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| {
                names[a.skill_id]
                    .as_bytes()
                    .cmp(names[b.skill_id].as_bytes())
            })
    });
    Ok(scored)
}

/// Ranks every skill for `prompt` over compact rows plus the shared
/// sorted dictionary, with the exact accumulation order, arithmetic,
/// fire formula and tie order of [`rank_lazy_with_deadline`].
///
/// # Errors
/// Returns an error when `names` does not match the skill count, or
/// when the dictionary has an invalid ID width.
#[allow(clippy::too_many_lines)]
pub fn rank_compact_with_deadline(
    model: &Model<'_>,
    dictionary: CompactDictionary<'_>,
    entries: &[&[u8]],
    names: &[&str],
    prompt: &str,
    deadline: Option<crate::Deadline>,
) -> Result<Vec<ScoredSemantic>> {
    if names.len() != entries.len() {
        return Err(SemanticError::new("names length != skill count"));
    }
    let n = entries.len();
    let shape = shape_cue(prompt);
    if n == 0 {
        return Ok(Vec::new());
    }
    let stride = match dictionary.id_width() {
        2 => 8usize,
        4 => 10usize,
        _ => return Err(SemanticError::new("bad compact term id width")),
    };
    let extracted = extract_request_prefix(prompt, PROMPT_MAX_CHARS);
    let text = extracted.as_str();

    // Distinct query terms in first-occurrence order (as the reference).
    let mut seen: HashSet<String> = HashSet::new();
    let mut distinct: Vec<String> = Vec::new();
    for token in word_tokens(text) {
        if seen.insert(token.clone()) {
            distinct.push(token);
            if distinct.len() >= MAX_QUERY_TERMS {
                break;
            }
        }
    }
    // Query terms present in the shared dictionary, sorted by term ID
    // (which is byte order) for a two-pointer merge with each row's
    // strictly ascending IDs. The original query index is retained so
    // additions happen in exact query order after the merge.
    let mut sorted_query: Vec<(usize, u32)> = distinct
        .iter()
        .enumerate()
        .filter_map(|(i, term)| dictionary.lookup(term.as_bytes()).map(|id| (i, id)))
        .collect();
    sorted_query.sort_by_key(|&(_, id)| id);

    let mut bm_name = vec![0.0f64; n];
    let mut bm_desc = vec![0.0f64; n];
    let mut bm_body = vec![0.0f64; n];

    let mut matched: Vec<(usize, (i16, i16, i16))> = Vec::new();
    for doc in 0..n {
        if deadline.is_some_and(|d| d.expired()) {
            break;
        }
        let Some(row) = entries.get(doc).copied() else {
            continue;
        };
        matched.clear();
        let mut query_at = 0usize;
        let mut ok = row.len() >= 8;
        let term_count = if ok {
            usize_of_u32(u32::from_le_bytes([row[4], row[5], row[6], row[7]]))
        } else {
            0
        };
        let mut pos = 8usize;
        if ok
            && term_count
                .checked_mul(stride)
                .and_then(|len| len.checked_add(8))
                .is_none_or(|end| end > row.len())
        {
            ok = false;
        }
        if ok {
            for _ in 0..term_count {
                let Some(id) = compact_id_at(row, pos, dictionary.id_width()) else {
                    ok = false;
                    break;
                };
                let Ok(id32) = u32::try_from(id) else {
                    ok = false;
                    break;
                };
                let Some(w_at) = pos.checked_add(dictionary.id_width()) else {
                    ok = false;
                    break;
                };
                let Some(w0) = row.get(w_at..w_at + 2) else {
                    ok = false;
                    break;
                };
                let Some(w1) = row.get(w_at + 2..w_at + 4) else {
                    ok = false;
                    break;
                };
                let Some(w2) = row.get(w_at + 4..w_at + 6) else {
                    ok = false;
                    break;
                };
                while query_at < sorted_query.len() && sorted_query[query_at].1 < id32 {
                    query_at += 1;
                }
                if query_at < sorted_query.len() && sorted_query[query_at].1 == id32 {
                    matched.push((
                        sorted_query[query_at].0,
                        (
                            i16::from_le_bytes([w0[0], w0[1]]),
                            i16::from_le_bytes([w1[0], w1[1]]),
                            i16::from_le_bytes([w2[0], w2[1]]),
                        ),
                    ));
                }
                pos += stride;
            }
        }
        if !ok {
            continue;
        }
        matched.sort_by_key(|(qi, _)| *qi);
        for &(_, (wn, wd, wb)) in &matched {
            bm_name[doc] += f64::from(wn) / WEIGHT_SCALE;
            bm_desc[doc] += f64::from(wd) / WEIGHT_SCALE;
            bm_body[doc] += f64::from(wb) / WEIGHT_SCALE;
        }
    }

    let prompt_vec = prompt_vector(model, text);
    let has_prompt_vec = prompt_vec.iter().any(|&v| v != 0.0);

    let mut cosines = vec![0.0f64; n];
    if has_prompt_vec {
        for (doc, slot) in cosines.iter_mut().enumerate() {
            if deadline.is_some_and(|d| d.expired()) {
                break;
            }
            let Some(entry) = entries.get(doc).copied() else {
                continue;
            };
            let Some(dim_raw) = entry.get(..4) else {
                continue;
            };
            let dim = u32::from_le_bytes([dim_raw[0], dim_raw[1], dim_raw[2], dim_raw[3]]) as usize;
            if dim != model.dim || entry.len() < dim + 4 {
                continue;
            }
            let row_start = entry.len() - dim;
            let Some(scale_raw) = entry.get(row_start - 4..row_start) else {
                continue;
            };
            let scale = f64::from(f32::from_le_bytes([
                scale_raw[0],
                scale_raw[1],
                scale_raw[2],
                scale_raw[3],
            ]));
            if !scale.is_finite() {
                continue;
            }
            let mut dot = 0.0f64;
            for (j, &byte) in entry[row_start..].iter().enumerate() {
                let skill_value = f64::from(i8::from_le_bytes([byte])) * scale;
                dot += prompt_vec[j] * skill_value;
            }
            *slot = dot;
        }
    }

    let mut scored: Vec<ScoredSemantic> = Vec::with_capacity(n);
    for doc in 0..n {
        let combo = (bm_name[doc] + bm_desc[doc]) + bm_body[doc];
        let score = combo + VEC_ALPHA * cosines[doc];
        let fire = bm_desc[doc] + FIRE_COS * cosines[doc] - FIRE_SHAPE_PENALTY * shape;
        scored.push(ScoredSemantic {
            skill_id: doc,
            score,
            bm25_combo: combo,
            bm25_desc: bm_desc[doc],
            cosine: cosines[doc],
            fire,
        });
    }
    scored.sort_by(|a, b| {
        b.score
            .partial_cmp(&a.score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| {
                names[a.skill_id]
                    .as_bytes()
                    .cmp(names[b.skill_id].as_bytes())
            })
    });
    Ok(scored)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn model() -> &'static Model<'static> {
        Model::embedded().expect("embedded blob validates")
    }

    #[test]
    fn long_term_round_trips() {
        // The reference tokeniser has no token-length cap: a body
        // containing one 70,000-byte token must build and round-trip
        // (entry term lengths are u32, not u16).
        let model = model();
        let body = format!("{} pdf pages", "z".repeat(70_000));
        let entry =
            build_skill(model, "long-skill", "Long token skill", &body).expect("long term builds");
        let parsed = crate::semantic::SkillEntry::from_bytes(entry.as_bytes()).expect("round trip");
        assert_eq!(parsed.as_bytes(), entry.as_bytes());
    }

    #[test]
    fn nan_scale_is_rejected() {
        let model = model();
        let entry = build_skill(model, "pdf-tools", "Make PDF files", "pdf body").expect("build");
        let mut bytes = entry.as_bytes().to_vec();
        let dim = model.dim;
        let scale_at = bytes.len() - dim - 4;
        bytes[scale_at..scale_at + 4].copy_from_slice(&f32::NAN.to_bits().to_le_bytes());
        assert!(SkillEntry::from_bytes(&bytes).is_err());
        let mut inf = entry.as_bytes().to_vec();
        inf[scale_at..scale_at + 4].copy_from_slice(&f32::INFINITY.to_bits().to_le_bytes());
        assert!(SkillEntry::from_bytes(&inf).is_err());
    }

    #[test]
    fn header_only_validation_at_load() {
        static BYTES: &[u8] = include_bytes!("../data/rankb.bin");
        // A flipped vector byte is not noticed at load (header only),
        // but the opt-in full validation catches it.
        let mut mutated = BYTES.to_vec();
        let last = mutated.len() - 1;
        mutated[last] ^= 0xFF;
        let model = Model::from_blob(&mutated).expect("header still validates");
        assert!(model.validate_all().is_err());
        assert!(model.validate_vectors().is_err());
        // A flipped header byte breaks the header checksum at load.
        let mut mutated = BYTES.to_vec();
        mutated[224] ^= 0xFF;
        assert!(Model::from_blob(&mutated).is_err());
        // A flipped vocabulary byte breaks the section checksum only.
        let mut mutated = BYTES.to_vec();
        mutated[300] ^= 0xFF;
        let model = Model::from_blob(&mutated).expect("header still validates");
        assert!(model.validate_all().is_err());
    }

    #[test]
    fn blob_loads_and_vectors_checksum() {
        let m = model();
        assert_eq!(m.vocab_count(), 29_528);
        assert_eq!(m.n_vec_rows(), 15_000);
        assert_eq!(m.dim(), 256);
        assert_eq!(m.token(0), Some("[PAD]"));
        assert_eq!(m.token_id("[UNK]"), Some(1));
        assert_eq!(m.token_id("playing"), Some(1658));
        m.validate_vectors().expect("vector checksum");
        m.validate_all().expect("all section checksums");
        // Reference idf: absent term exceeds a common term.
        assert!(m.ref_idf("zzqqxnever") > m.ref_idf("file"));
    }

    #[test]
    fn toks_matches_reference() {
        assert_eq!(
            word_tokens("Hello, WORLD! c++ résumé-coöperate file.py line 42"),
            vec![
                "hello", "world", "c++", "resum", "cooperat", "file", "py", "line", "42"
            ]
        );
        assert_eq!(
            word_tokens("αλφα βήτα"),
            vec!["α", "λ", "φ", "α", "β", "η", "τ", "α"]
        );
        assert_eq!(
            word_tokens("a×b ¼ test"),
            vec!["×", "b", "1", "⁄", "4", "test"]
        );
        assert_eq!(
            word_tokens("İstanbul ǅenana ΣΟΦΟΣ σόφος"),
            vec![
                "istanbul", "dzenana", "σ", "ο", "φ", "ο", "ς", "σ", "ο", "φ", "ο", "ς"
            ]
        );
        assert_eq!(
            word_tokens("don't stop--believin' file-name_test.pdf"),
            vec![
                "don", "t", "stop", "believin", "file", "name", "test", "pdf"
            ]
        );
        assert_eq!(
            word_tokens("🎉party time 100%"),
            vec!["🎉", "party", "time", "100"]
        );
        // Final-sigma context: `|` and U+0383 (unassigned) are not
        // case-ignorable, so Σ is word-final; `:` is MidLetter.
        assert_eq!(word_tokens("ΟΣ|Α"), vec!["ο", "ς", "α"]);
        assert_eq!(word_tokens("ΑΣ\u{383}â"), vec!["α", "ς", "\u{383}"]); // â folds to stopword "a"
        assert_eq!(word_tokens("ΟΣ:Α"), vec!["ο", "σ", "α"]);
        assert_eq!(word_tokens(""), Vec::<String>::new());
        assert_eq!(
            word_tokens("the skill and the claude"),
            Vec::<String>::new()
        );
        // Hangul decomposes to jamo single-char tokens.
        assert_eq!(word_tokens("한"), vec!["\u{1112}", "\u{1161}", "\u{11ab}"]);
    }

    #[test]
    fn stem_matches_reference() {
        assert_eq!(stem_token("tools"), "tool");
        assert_eq!(stem_token("cleaning"), "clean");
        assert_eq!(stem_token("flies"), "fli");
        assert_eq!(stem_token("sourdough"), "sourdough");
        assert_eq!(stem_token("make"), "make");
        assert_eq!(stem_token("creates"), "creat");
        assert_eq!(stem_token("ies"), "ies");
        assert_eq!(stem_token("c++"), "c++");
    }

    #[test]
    fn shape_cue_matches_reference() {
        assert_eq!(shape_cue("what is a fermata in piano music"), 1.0);
        assert_eq!(shape_cue("how do I fix this login bug"), 0.0);
        assert_eq!(shape_cue("explain recursion simply"), 0.0);
        assert_eq!(shape_cue("should I use websockets or polling"), 1.0);
        assert_eq!(shape_cue("make a chart"), 0.0);
        assert_eq!(shape_cue(""), 0.0);
        assert_eq!(shape_cue("🎉 what is love"), 1.0);
    }

    fn wordpiece_strings(text: &str) -> Vec<String> {
        let m = model();
        vec_token_ids(m, text)
            .iter()
            .filter_map(|&id| m.token(id).map(ToOwned::to_owned))
            .collect()
    }

    #[test]
    fn wordpiece_matches_reference() {
        let m = model();
        assert_eq!(wordpiece_ids(m, "sourdough"), vec![13774, 25803, 4609]);
        assert_eq!(wordpiece_ids(m, "zzqqx"), vec![68, 1486, 3166, 3166, 1601]);
        assert_eq!(wordpiece_ids(m, &"a".repeat(101)), vec![unk_id(m)]);
        assert_eq!(wordpiece_strings("playing"), vec!["playing"]);
        assert_eq!(wordpiece_strings("résumé"), vec!["resume"]);
        assert_eq!(wordpiece_strings("the cat"), vec!["the", "cat"]);
        assert_eq!(wordpiece_strings("🎉"), Vec::<String>::new());
        assert_eq!(wordpiece_strings(""), Vec::<String>::new());
    }

    #[test]
    fn extract_drops_stack_and_logs() {
        let sample = "please fix my bowl\nTraceback (most recent call last):\n  File \"lathe.py\", line 12, in turn\n    x = None.foo()\nNameError: name 'x' is not defined\n2024-01-01 INFO server started on port 8080\nthe bowl blank keeps flying off the lathe when I tighten it";
        assert_eq!(
            extract_request(sample),
            "please fix my bowl\nthe bowl blank keeps flying off the lathe when I tighten it"
        );
        assert_eq!(extract_request(""), "");
        assert_eq!(
            extract_request("just a short request"),
            "just a short request"
        );
    }

    #[test]
    fn extract_fallback_for_pure_paste() {
        let noise = "x = f(y)\n".repeat(200);
        let out = extract_request(&noise);
        // Almost nothing survives classification: first+last 600 chars.
        assert_eq!(out.chars().count(), 1201);
        assert!(out.starts_with("x = f(y)"));
    }

    #[test]
    fn extract_prefix_respects_character_limit_and_fallback() {
        let prose = "Crée un document avec ces données et garde le titre.\n".repeat(100);
        assert_eq!(
            extract_request_prefix(&prose, PROMPT_MAX_CHARS),
            take_chars(&prose, PROMPT_MAX_CHARS)
        );

        // That same prose already fills the prefix, but it accounts for too
        // little of the whole input once the pasted noise is included.
        let paste = prose + &"x = f(y)\n".repeat(8000);
        let fallback = format!("{}\n{}", take_chars(&paste, 600), last_chars(&paste, 600));
        assert_eq!(extract_request_prefix(&paste, PROMPT_MAX_CHARS), fallback);
    }

    #[test]
    fn lazy_rank_rejects_truncated_terms_after_the_query_is_exhausted() {
        let model = model();
        let skill = build_skill(model, "alpha", "alpha", "zeta zzextra").unwrap();
        let payload = skill.as_bytes();
        let valid = rank_lazy_with_deadline(model, &[payload], &["alpha"], "alpha", None).unwrap();
        assert!(valid[0].bm25_combo > 0.0);

        // Keep the matching alpha term and the later zeta term, but
        // truncate the weights of the last term. Discard all BM25 matches.
        let term_end = payload.len() - 4 - model.dim;
        let truncated = &payload[..term_end - 1];
        let invalid =
            rank_lazy_with_deadline(model, &[truncated], &["alpha"], "alpha", None).unwrap();
        assert_eq!(invalid[0].bm25_combo.to_bits(), 0);
        assert_eq!(invalid[0].bm25_desc.to_bits(), 0);
    }

    /// Deterministic PRNG for fuzz-style section/blob mutation tests.
    struct Rng(u64);

    impl Rng {
        fn next(&mut self) -> u64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            self.0
        }
    }

    #[test]
    #[allow(clippy::cast_possible_truncation)] // test RNG indices only
    fn section_readers_survive_mutations() {
        let m = model();
        let skills = [
            SkillInput {
                name: "alpha",
                description: "Alpha topic words",
                body: "alpha body text",
            },
            SkillInput {
                name: "beta",
                description: "Beta topic words",
                body: "beta body text",
            },
        ];
        let blobs: Vec<Option<Vec<u8>>> = skills
            .iter()
            .map(|skill| {
                Some(
                    build_skill(m, skill.name, skill.description, skill.body)
                        .expect("entry")
                        .as_bytes()
                        .to_vec(),
                )
            })
            .collect();
        let entries: Vec<crate::index::NewEntry<'_>> = skills
            .iter()
            .zip(&blobs)
            .map(|(skill, blob)| crate::index::NewEntry {
                name: skill.name,
                dir_name: skill.name,
                kind: crate::index::KIND_ENABLED,
                stamp: crate::index::FileStamp::ZERO,
                aux_stamp: crate::index::FileStamp::ZERO,
                content_hash: 0,
                payload: blob.as_deref().expect("blob"),
            })
            .collect();
        let file_bytes = crate::index::build_file(&entries, true).expect("index file");
        assert!(crate::index::IndexFile::load_from_bytes(file_bytes.clone()).is_some());
        let sent = file_bytes;
        let mut rng = Rng(0x2545_F491_4F6C_DD1D);
        for _ in 0..20_000 {
            let mut mutated = sent.clone();
            let edits = 1 + (rng.next() % 6) as usize;
            for _ in 0..edits {
                match rng.next() % 3 {
                    0 if !mutated.is_empty() => {
                        let at = (rng.next() as usize) % mutated.len();
                        mutated[at] = rng.next().to_le_bytes()[0];
                    }
                    1 if !mutated.is_empty() => {
                        let at = (rng.next() as usize) % mutated.len();
                        mutated.remove(at);
                    }
                    _ => {
                        let at = (rng.next() as usize) % (mutated.len() + 1);
                        mutated.insert(at, rng.next().to_le_bytes()[0]);
                    }
                }
            }
            let _ = crate::index::IndexFile::load_from_bytes(mutated.clone());
            let _ = rank_lazy_with_deadline(m, &[], &[], "anything", None);
        }
    }

    #[test]
    #[allow(clippy::cast_possible_truncation)] // test RNG indices only
    fn blob_reader_survives_mutations() {
        static BYTES: &[u8] = include_bytes!("../data/rankb.bin");
        let mut rng = Rng(0x1234_5678_9abc_def0);
        for _ in 0..200 {
            let mut mutated = BYTES.to_vec();
            let at = (rng.next() as usize) % mutated.len();
            mutated[at] ^= 0x5A;
            let _ = Model::from_blob(&mutated);
        }
        for cut in [0usize, 1, 100, 199, 200, 201, 1000, 100_000] {
            let _ = Model::from_blob(&BYTES[..cut.min(BYTES.len())]);
        }
        let _ = Model::from_blob(&[]);
    }

    #[test]
    fn skill_entry_is_deterministic_and_validated() {
        let m = model();
        let first = build_skill(
            m,
            "pdf-tools",
            "Extract tables from PDFs",
            "Body text here.",
        )
        .expect("build");
        let second = build_skill(
            m,
            "pdf-tools",
            "Extract tables from PDFs",
            "Body text here.",
        )
        .expect("build again");
        assert_eq!(first, second);
        assert_eq!(
            SkillEntry::from_bytes(first.as_bytes()).expect("roundtrip"),
            first
        );
        // Name-fallback vector path (blank description) also roundtrips.
        let fallback = build_skill(m, "some-tool", "   ", "anything").expect("build");
        assert_eq!(
            SkillEntry::from_bytes(fallback.as_bytes()).expect("roundtrip"),
            fallback
        );
        // Truncations and trailing bytes are rejected, never panic.
        for cut in [0usize, 1, 4, 8, 12, first.len() - 1] {
            assert!(SkillEntry::from_bytes(&first.as_bytes()[..cut]).is_err());
        }
        let mut trailing = first.as_bytes().to_vec();
        trailing.push(0);
        assert!(SkillEntry::from_bytes(&trailing).is_err());
        // Empty catalogue ranks empty.
        assert_eq!(
            rank_lazy_with_deadline(m, &[], &[], "anything", None)
                .expect("rank")
                .len(),
            0
        );
    }

    #[test]
    fn lazy_reader_rejects_garbage() {
        assert!(crate::index::IndexFile::load_from_bytes(Vec::new()).is_none());
        assert!(crate::index::IndexFile::load_from_bytes(b"garbage-garbage".to_vec()).is_none());
    }
}
