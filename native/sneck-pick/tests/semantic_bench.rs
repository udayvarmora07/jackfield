//! Cost measurements for the semantic ranker (ignored by default).
//!
//! Run with:
//!   cargo test --release --test `semantic_bench` bench -- --ignored --nocapture
//!
//! Prints, for catalogues of 74 / 1,000 / 10,000 synthetic skills
//! (descriptions ~25 tokens, bodies ~800 tokens, like the real
//! catalogue): index file size, build time, index-parse
//! time, and per-prompt in-process rank time (median) through the
//! production lazy path. Also measures embedded blob parsing and
//! vector-checksum validation.

use sneck_pick::semantic::{Model, SkillInput, build_skill, rank_lazy_with_deadline};
use std::time::Instant;

static BLOB_BYTES: &[u8] = include_bytes!("../data/rankb.bin");

fn synthetic_skills(count: usize) -> Vec<(String, String, String)> {
    let syllables = [
        "ka", "ze", "lo", "ra", "mi", "tu", "pa", "ven", "dor", "sil", "anqu", "bre", "cor", "del",
        "est", "for", "gan", "hel", "ist", "jor", "kel", "lum", "mor", "nal", "ost", "pel", "quil",
        "ron", "sel", "tor", "um", "vel", "wor", "xan", "yor", "zal",
    ];
    let word = |a: usize, b: usize| {
        format!(
            "{}{}",
            syllables[a % syllables.len()],
            syllables[b % syllables.len()]
        )
    };
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let name = format!("skill-{i}-{}", word(i, i * 7));
        let description = (0..25)
            .map(|k| word(i + k, i * 3 + k * 11))
            .collect::<Vec<_>>()
            .join(" ");
        let body = (0..100)
            .map(|line| {
                (0..8)
                    .map(|k| word(i + line * 8 + k, i * 5 + k * 13 + line))
                    .collect::<Vec<_>>()
                    .join(" ")
            })
            .collect::<Vec<_>>()
            .join(". ");
        out.push((name, description, body));
    }
    out
}

fn median(mut values: Vec<f64>) -> f64 {
    values.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    if values.is_empty() {
        return 0.0;
    }
    values[values.len() / 2]
}

#[test]
#[ignore = "benchmark: run explicitly with --ignored in release mode"]
#[allow(clippy::cast_precision_loss)] // prompt count is 200, exact in f64
#[allow(clippy::too_many_lines)] // one linear bench pass
fn bench() {
    // Startup: first embedded parse (OnceLock) in this process.
    let start = Instant::now();
    let model = Model::embedded().expect("embedded model");
    let parse_ms = start.elapsed().as_secs_f64() * 1e3;
    let start = Instant::now();
    model.validate_vectors().expect("vector checksum");
    let validate_ms = start.elapsed().as_secs_f64() * 1e3;
    // Zero-parse start: repeated header-only loads plus one lookup
    // each (the per-prompt process start cost, semantic work only).
    let mut start_times = Vec::new();
    for _ in 0..2000 {
        let start = Instant::now();
        let fresh = Model::from_blob(BLOB_BYTES).expect("fresh parse");
        std::hint::black_box(fresh.token_id("sourdough"));
        std::hint::black_box(fresh.ref_idf("file"));
        start_times.push(start.elapsed().as_secs_f64() * 1e6);
    }
    println!(
        "BENCH blob_parse_ms={parse_ms:.3} validate_vectors_ms={validate_ms:.3} start_plus_lookup_us={:.3}",
        median(start_times)
    );

    let prompts: Vec<String> = (0..200)
        .map(|i| {
            format!(
                "please fix the {} and {} for my project number {i}",
                "word", "thing"
            )
        })
        .collect();
    let prompts: Vec<String> = prompts
        .iter()
        .map(|p| {
            p.replace("word", &format!("{}{}", "ka", "lo"))
                .replace("thing", "zelora")
        })
        .collect();

    for count in [74usize, 1_000, 10_000] {
        let mut owned = synthetic_skills(count);
        owned.sort_by(|a, b| a.0.cmp(&b.0));
        let skills: Vec<SkillInput<'_>> = owned
            .iter()
            .map(|(n, d, b)| SkillInput {
                name: n,
                description: d,
                body: b,
            })
            .collect();
        let names: Vec<&str> = skills.iter().map(|s| s.name).collect();
        let start = Instant::now();
        let blobs: Vec<Option<Vec<u8>>> = skills
            .iter()
            .map(|s| {
                Some(
                    build_skill(model, s.name, s.description, s.body)
                        .expect("entry")
                        .as_bytes()
                        .to_vec(),
                )
            })
            .collect();
        let entries: Vec<sneck_pick::index::NewEntry<'_>> = skills
            .iter()
            .zip(&blobs)
            .map(|(skill, blob)| sneck_pick::index::NewEntry {
                name: skill.name,
                dir_name: skill.name,
                kind: sneck_pick::index::KIND_ENABLED,
                stamp: sneck_pick::index::FileStamp::ZERO,
                aux_stamp: sneck_pick::index::FileStamp::ZERO,
                content_hash: 0,
                payload: blob.as_deref().expect("blob"),
            })
            .collect();
        let file_bytes = sneck_pick::index::build_file(&entries, true).expect("index file");
        let build_ms = start.elapsed().as_secs_f64() * 1e3;
        let file_len = file_bytes.len();
        let start = Instant::now();
        let index = sneck_pick::index::IndexFile::load_from_bytes(file_bytes).expect("parse");
        let payloads: Vec<&[u8]> = index
            .entries()
            .iter()
            .enumerate()
            .map(|(i, _)| index.payload(i).expect("payload"))
            .collect();
        let parse_sections_ms = start.elapsed().as_secs_f64() * 1e3;
        let mut rank_times = Vec::new();
        let mut pick_times = Vec::new();
        for prompt in &prompts {
            let start = Instant::now();
            let ranked =
                rank_lazy_with_deadline(model, &payloads, &names, prompt, None).expect("rank");
            rank_times.push(start.elapsed().as_secs_f64() * 1e3);
            assert_eq!(ranked.len(), count);
            let start = Instant::now();
            let _ = ranked
                .first()
                .filter(|top| top.fire > sneck_pick::semantic::THRESH_STRICT);
            pick_times.push(start.elapsed().as_secs_f64() * 1e3);
        }
        println!(
            "BENCH skills={count} index_bytes={file_len} build_ms={build_ms:.2} parse_index_ms={parse_sections_ms:.2} rank_median_ms={:.3} rank_mean_ms={:.3} pick_median_ms={:.3}",
            median(rank_times.clone()),
            rank_times.iter().sum::<f64>() / rank_times.len() as f64,
            median(pick_times),
        );
    }
}
