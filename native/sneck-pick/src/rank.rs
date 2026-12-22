//! Ranking behind one small interface: [`pick`], [`rank`], and
//! [`rank_entries`] for policy-filtered subsets.
//!
//! The ranker is the frozen meaning-based rankB (`semantic` module):
//! `rank` returns every candidate scored (best first, name-ascending
//! on ties, as the reference orders them), and `pick` applies the
//! strict fire threshold to the top-ranked skill only —
//! reference-exact firing. There is no BM25 fallback: an incomplete
//! index ranks nothing.

use crate::index::{EntryMeta, IndexFile};
use crate::semantic;

/// Selection threshold for firing, in reference fire-score units.
pub const PICK_THRESHOLD: f64 = semantic::THRESH_STRICT;

/// The one firing predicate shared by `pick`, the hook, and
/// `explain`: strictly above the threshold. A NaN fire score fails
/// closed (every comparison with NaN is false).
#[must_use]
pub fn fires(fire: f64) -> bool {
    fire > PICK_THRESHOLD
}

/// One scored skill. `score` is the reference rank score (reported by
/// `explain` rounded to 4 decimals); `fire` is the strict-mode firing
/// score the pick decision reads.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Scored<'a> {
    pub entry: &'a EntryMeta,
    pub entry_index: usize,
    pub score: f64,
    pub fire: f64,
}

/// The single pick, if the top-ranked skill fires.
pub type Pick<'a> = Scored<'a>;

/// Ranks the given entry indices (into `index.entries()`), best
/// first, at most `k` entries. An incomplete index ranks nothing.
#[must_use]
pub fn rank_entries<'a>(
    index: &'a IndexFile,
    allowed: &[usize],
    prompt: &str,
    k: usize,
    deadline: Option<crate::Deadline>,
) -> Vec<Scored<'a>> {
    if k == 0 || !index.complete() {
        return Vec::new();
    }
    let (Some(model), Some(entries)) = (
        semantic::Model::embedded(),
        allowed
            .iter()
            .map(|&i| index.entries().get(i))
            .collect::<Option<Vec<&EntryMeta>>>(),
    ) else {
        return Vec::new();
    };
    let names: Vec<&str> = entries.iter().map(|e| e.name.as_str()).collect();
    let ranked = if index.is_compact() {
        let Some(payloads) = allowed
            .iter()
            .map(|&i| index.compact_payload(i))
            .collect::<Option<Vec<&[u8]>>>()
        else {
            return Vec::new();
        };
        let Ok(ranked) = semantic::rank_compact_with_deadline(
            model,
            index.dictionary(),
            &payloads,
            &names,
            prompt,
            deadline,
        ) else {
            return Vec::new();
        };
        ranked
    } else {
        let Some(payloads) = allowed
            .iter()
            .map(|&i| index.payload(i))
            .collect::<Option<Vec<&[u8]>>>()
        else {
            return Vec::new();
        };
        let Ok(ranked) =
            semantic::rank_lazy_with_deadline(model, &payloads, &names, prompt, deadline)
        else {
            return Vec::new();
        };
        ranked
    };
    let mut out: Vec<Scored<'a>> = Vec::new();
    for scored in ranked {
        let Some(&entry_index) = allowed.get(scored.skill_id) else {
            continue;
        };
        let Some(entry) = index.entries().get(entry_index) else {
            continue;
        };
        out.push(Scored {
            entry,
            entry_index,
            score: scored.score,
            fire: scored.fire,
        });
        if out.len() >= k {
            break;
        }
    }
    out
}

/// Ranks all enabled entries of a complete index, best first.
#[must_use]
pub fn rank<'a>(index: &'a IndexFile, prompt: &str, k: usize) -> Vec<Scored<'a>> {
    rank_entries(index, &index.enabled_entries(), prompt, k, None)
}

/// The single best pick for `prompt` over all enabled entries: the
/// top-ranked skill, only when it fires. Reference-exact: if the top
/// skill does not fire, nothing is picked.
#[must_use]
pub fn pick<'a>(index: &'a IndexFile, prompt: &str) -> Option<Pick<'a>> {
    pick_with_deadline(index, prompt, None)
}

/// [`pick`] with a deadline.
#[must_use]
pub fn pick_with_deadline<'a>(
    index: &'a IndexFile,
    prompt: &str,
    deadline: Option<crate::Deadline>,
) -> Option<Pick<'a>> {
    rank_entries(index, &index.enabled_entries(), prompt, 1, deadline)
        .into_iter()
        .next()
        .filter(|top| fires(top.fire))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::index::{FileStamp, IndexFile, KIND_ENABLED, NewEntry, build_file};

    fn sample_index() -> IndexFile {
        let model = semantic::Model::embedded().expect("model");
        let skills: [(&str, &str, &str); 3] = [
            (
                "csv-clean",
                "Clean CSV spreadsheets and rows of data",
                "columns rows data cleaning",
            ),
            (
                "image-resize",
                "Resize and crop images and pictures",
                "image dimensions width height",
            ),
            (
                "pdf-tools",
                "Make PDF files from documents, render pages to PDF",
                "pdf pages rendering documents",
            ),
        ];
        let blobs: Vec<Option<Vec<u8>>> = skills
            .iter()
            .map(|(name, desc, body)| {
                Some(
                    semantic::build_skill(model, name, desc, body)
                        .expect("entry")
                        .as_bytes()
                        .to_vec(),
                )
            })
            .collect();
        let entries: Vec<NewEntry<'_>> = skills
            .iter()
            .zip(&blobs)
            .map(|((name, _, _), blob)| NewEntry {
                name,
                dir_name: name,
                kind: KIND_ENABLED,
                stamp: FileStamp::ZERO,
                aux_stamp: FileStamp::ZERO,
                content_hash: 0,
                payload: blob.as_deref().expect("blob"),
            })
            .collect();
        let bytes = build_file(&entries, true).expect("build file");
        IndexFile::load_from_bytes(bytes).expect("load")
    }

    #[test]
    fn rank_orders_by_semantic_score() {
        let index = sample_index();
        let ranked = rank(&index, "make a pdf from this document", 10);
        assert_eq!(ranked.len(), 3);
        assert_eq!(ranked[0].entry.name, "pdf-tools");
        assert!(ranked[0].score >= ranked[1].score);
        assert_eq!(rank(&index, "make a pdf", 0).len(), 0);
        assert_eq!(rank(&index, "make a pdf", 1).len(), 1);
    }

    #[test]
    fn pick_is_top_only_and_requires_fire() {
        let index = sample_index();
        let prompt = "make a pdf from this document please";
        let ranked = rank(&index, prompt, 10);
        let picked = pick(&index, prompt);
        match picked {
            Some(top) => {
                assert_eq!(top.entry_index, ranked[0].entry_index);
                assert!(fires(top.fire));
            }
            None => {
                assert!(!fires(ranked[0].fire));
            }
        }
        assert!(pick(&index, "zzzqqq xwkj").is_none());
    }

    #[test]
    fn nan_scale_entry_is_rejected_by_the_writer() {
        let model = semantic::Model::embedded().expect("model");
        let entry = semantic::build_skill(
            model,
            "pdf-tools",
            "Make PDF files from documents",
            "pdf pages rendering",
        )
        .expect("entry");
        let mut blob = entry.as_bytes().to_vec();
        let scale_at = blob.len() - model.dim() - 4;
        blob[scale_at..scale_at + 4].copy_from_slice(&f32::NAN.to_bits().to_le_bytes());
        let blobs = [Some(blob)];
        let entries = vec![NewEntry {
            name: "pdf-tools",
            dir_name: "pdf-tools",
            kind: KIND_ENABLED,
            stamp: FileStamp::ZERO,
            aux_stamp: FileStamp::ZERO,
            content_hash: 0,
            payload: blobs[0].as_deref().expect("blob"),
        }];
        // Item 8: the writer (and loader) refuse a non-finite-scale
        // payload outright instead of ranking it to NaN scores.
        assert!(build_file(&entries, true).is_none());
    }

    #[test]
    fn compact_index_rank_matches_v2_reference_exactly() {
        let model = semantic::Model::embedded().expect("model");
        let skills: [(&str, &str, &str); 5] = [
            (
                "alpha-copy",
                "Summarize long documents and extract key points",
                "summary document notes",
            ),
            (
                "beta-copy",
                "Summarize long documents and extract key points",
                "summary document notes",
            ),
            (
                "csv-clean",
                "Clean CSV spreadsheets and rows of data",
                "columns rows data cleaning",
            ),
            (
                "image-resize",
                "Resize and crop images and pictures",
                "image dimensions width height",
            ),
            (
                "pdf-tools",
                "Make PDF files from documents, render pages to PDF",
                "pdf pages rendering documents",
            ),
        ];
        let blobs: Vec<Vec<u8>> = skills
            .iter()
            .map(|(name, desc, body)| {
                semantic::build_skill(model, name, desc, body)
                    .expect("entry")
                    .as_bytes()
                    .to_vec()
            })
            .collect();
        let entries: Vec<NewEntry<'_>> = skills
            .iter()
            .zip(&blobs)
            .map(|((name, _, _), payload)| NewEntry {
                name,
                dir_name: name,
                kind: KIND_ENABLED,
                stamp: FileStamp::ZERO,
                aux_stamp: FileStamp::ZERO,
                content_hash: 0,
                payload,
            })
            .collect();
        let bytes = build_file(&entries, true).expect("build compact index");
        let index = IndexFile::load_from_bytes(bytes).expect("load compact index");
        let enabled = index.enabled_entries();
        assert_eq!(enabled.len(), skills.len());
        for (i, payload) in blobs.iter().enumerate() {
            assert_eq!(index.payload(enabled[i]), Some(payload.as_slice()));
        }
        let payload_refs: Vec<&[u8]> = blobs.iter().map(Vec::as_slice).collect();
        let names: Vec<&str> = skills.iter().map(|(name, _, _)| *name).collect();
        let rows: Vec<&[u8]> = enabled
            .iter()
            .map(|&i| index.compact_payload(i).expect("compact row"))
            .collect();
        let prompts = [
            "make a pdf from this document",
            "resize image crop",
            "clean spreadsheet csv rows",
            "summarize long document notes",
            "zzzqqq xwkj",
            "",
        ];
        for prompt in prompts {
            let reference =
                semantic::rank_lazy_with_deadline(model, &payload_refs, &names, prompt, None)
                    .expect("v2 rank");
            let compact = semantic::rank_compact_with_deadline(
                model,
                index.dictionary(),
                &rows,
                &names,
                prompt,
                None,
            )
            .expect("compact rank");
            assert_eq!(reference.len(), compact.len());
            for (a, b) in reference.iter().zip(&compact) {
                assert_eq!(a.skill_id, b.skill_id, "prompt={prompt:?}");
                assert_eq!(a.score.to_bits(), b.score.to_bits(), "prompt={prompt:?}");
                assert_eq!(
                    a.bm25_combo.to_bits(),
                    b.bm25_combo.to_bits(),
                    "prompt={prompt:?}"
                );
                assert_eq!(
                    a.bm25_desc.to_bits(),
                    b.bm25_desc.to_bits(),
                    "prompt={prompt:?}"
                );
                assert_eq!(a.cosine.to_bits(), b.cosine.to_bits(), "prompt={prompt:?}");
                assert_eq!(a.fire.to_bits(), b.fire.to_bits(), "prompt={prompt:?}");
            }
            let via_rank = rank_entries(&index, &enabled, prompt, 10, None);
            assert_eq!(via_rank.len(), compact.len());
            for (scored, expected) in via_rank.iter().zip(&compact) {
                assert_eq!(scored.entry_index, enabled[expected.skill_id]);
                assert_eq!(scored.score.to_bits(), expected.score.to_bits());
                assert_eq!(scored.fire.to_bits(), expected.fire.to_bits());
            }
        }
        // An already-expired deadline stops the same loops in both
        // rankers and produces the same zero-score name ordering.
        let expired = crate::Deadline::after(std::time::Duration::from_millis(1));
        std::thread::sleep(std::time::Duration::from_millis(2));
        assert!(expired.expired());
        let reference = semantic::rank_lazy_with_deadline(
            model,
            &payload_refs,
            &names,
            prompts[0],
            Some(expired),
        )
        .expect("v2 deadline rank");
        let compact = semantic::rank_compact_with_deadline(
            model,
            index.dictionary(),
            &rows,
            &names,
            prompts[0],
            Some(expired),
        )
        .expect("compact deadline rank");
        assert_eq!(reference.len(), compact.len());
        for (a, b) in reference.iter().zip(&compact) {
            assert_eq!(a.skill_id, b.skill_id);
            assert_eq!(a.score.to_bits(), b.score.to_bits());
            assert_eq!(a.fire.to_bits(), b.fire.to_bits());
        }
    }

    #[test]
    fn incomplete_index_ranks_nothing() {
        let model = semantic::Model::embedded().expect("model");
        let entry = semantic::build_skill(
            model,
            "pdf-tools",
            "Make PDF files from documents",
            "pdf pages rendering",
        )
        .expect("entry");
        let entries = vec![NewEntry {
            name: "pdf-tools",
            dir_name: "pdf-tools",
            kind: KIND_ENABLED,
            stamp: FileStamp::ZERO,
            aux_stamp: FileStamp::ZERO,
            content_hash: 0,
            payload: entry.as_bytes(),
        }];
        let bytes = build_file(&entries, false).expect("build partial");
        let index = IndexFile::load_from_bytes(bytes).expect("load");
        assert!(!index.complete());
        assert_eq!(rank(&index, "make a pdf", 5).len(), 0);
        assert!(pick(&index, "make a pdf").is_none());
    }
}
