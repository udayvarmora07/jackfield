//! The 30 PORT.md golden cases against the Rust port.
//!
//! The fixture (`semantic_golden.jsonl`, generated from the frozen
//! `work/golden.json` with numbers as strings — the crate JSON parser
//! keeps no numeric payload) carries the expected top-5 ranking, the
//! strict pick, and the top skill's fire/BM25/cosine/shape values.
//! Scores in the frozen expectations are rounded to 4 decimals, so
//! agreement is checked to 1.5e-4.

use sneck_pick::json::{JsonValue, parse_json_value};
use sneck_pick::semantic::{Model, SkillInput, build_skill, rank_lazy_with_deadline};

fn field<'a>(object: &'a [(String, JsonValue)], key: &str) -> &'a JsonValue {
    object
        .iter()
        .find(|(name, _)| name == key)
        .map(|(_, value)| value)
        .expect("missing field")
}

fn as_str(value: &JsonValue) -> &str {
    match value {
        JsonValue::Str(s) => s,
        _ => panic!("expected string"),
    }
}

fn as_number(value: &JsonValue) -> f64 {
    as_str(value).parse().expect("numeric string")
}

fn as_array(value: &JsonValue) -> &Vec<JsonValue> {
    match value {
        JsonValue::Array(items) => items,
        _ => panic!("expected array"),
    }
}

fn as_object(value: &JsonValue) -> &Vec<(String, JsonValue)> {
    match value {
        JsonValue::Object(items) => items,
        _ => panic!("expected object"),
    }
}

#[test]
#[allow(clippy::too_many_lines)] // one fixture pass over all cases
fn golden_cases_match() {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/semantic_golden.jsonl");
    let text = std::fs::read_to_string(path).expect("golden fixture");
    let model = Model::embedded().expect("embedded model");
    let mut checked = 0usize;
    for line in text.lines().filter(|line| !line.trim().is_empty()) {
        let case = parse_json_value(line.as_bytes()).expect("fixture line parses");
        let case = as_object(&case);
        let id = as_str(field(case, "id")).to_owned();
        let prompt = as_str(field(case, "prompt")).to_owned();
        let mut owned_skills: Vec<(String, String, String)> = Vec::new();
        for skill in as_array(field(case, "skills")) {
            let skill = as_object(skill);
            owned_skills.push((
                as_str(field(skill, "name")).to_owned(),
                as_str(field(skill, "description")).to_owned(),
                as_str(field(skill, "body")).to_owned(),
            ));
        }
        owned_skills.sort_by(|a, b| a.0.cmp(&b.0));
        let skills: Vec<SkillInput<'_>> = owned_skills
            .iter()
            .map(|(name, description, body)| SkillInput {
                name,
                description,
                body,
            })
            .collect();
        let names: Vec<&str> = skills.iter().map(|s| s.name).collect();
        let blobs: Vec<Option<Vec<u8>>> = skills
            .iter()
            .map(|skill| {
                Some(
                    build_skill(model, skill.name, skill.description, skill.body)
                        .expect("build entry")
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
        let index = sneck_pick::index::IndexFile::load_from_bytes(file_bytes).expect("parse index");
        for (i, blob) in blobs.iter().enumerate() {
            assert_eq!(
                index.payload(i),
                blob.as_deref(),
                "{id}: canonical payload round trip"
            );
        }
        let payloads: Vec<&[u8]> = index
            .entries()
            .iter()
            .enumerate()
            .map(|(i, _)| index.payload(i).expect("payload"))
            .collect();
        let expected = as_object(field(case, "expected"));

        let ranked =
            rank_lazy_with_deadline(model, &payloads, &names, &prompt, None).expect("rank");
        let compact_payloads: Vec<&[u8]> = index
            .enabled_entries()
            .into_iter()
            .map(|i| index.compact_payload(i).expect("compact row"))
            .collect();
        let compact_ranked = sneck_pick::semantic::rank_compact_with_deadline(
            model,
            index.dictionary(),
            &compact_payloads,
            &names,
            &prompt,
            None,
        )
        .expect("compact rank");
        assert_eq!(ranked.len(), compact_ranked.len(), "{id}: compact length");
        for (a, b) in ranked.iter().zip(&compact_ranked) {
            assert_eq!(a.skill_id, b.skill_id, "{id}: compact order");
            assert_eq!(a.score.to_bits(), b.score.to_bits(), "{id}: compact score");
            assert_eq!(
                a.bm25_combo.to_bits(),
                b.bm25_combo.to_bits(),
                "{id}: compact combo"
            );
            assert_eq!(
                a.bm25_desc.to_bits(),
                b.bm25_desc.to_bits(),
                "{id}: compact desc"
            );
            assert_eq!(
                a.cosine.to_bits(),
                b.cosine.to_bits(),
                "{id}: compact cosine"
            );
            assert_eq!(a.fire.to_bits(), b.fire.to_bits(), "{id}: compact fire");
        }
        let expected_ranked = as_array(field(expected, "ranked"));
        assert_eq!(
            ranked.len().min(expected_ranked.len()),
            expected_ranked.len(),
            "{id}: ranked length"
        );
        for (position, (got, want)) in ranked.iter().zip(expected_ranked.iter()).enumerate() {
            let want = as_array(want);
            let want_name = as_str(&want[0]);
            let want_score = as_number(&want[1]);
            assert_eq!(names[got.skill_id], want_name, "{id}: rank {position} name");
            assert!(
                (got.score - want_score).abs() <= 1.5e-4,
                "{id}: rank {position} score {} vs {want_score}",
                got.score
            );
        }
        if let Some(top) = ranked.first() {
            assert!(
                (top.fire - as_number(field(expected, "fire_score"))).abs() <= 1.5e-4,
                "{id}: fire {}",
                top.fire
            );
            assert!(
                (top.bm25_desc - as_number(field(expected, "bm_desc_top"))).abs() <= 1.5e-4,
                "{id}: bm_desc {}",
                top.bm25_desc
            );
            assert!(
                (top.bm25_combo - as_number(field(expected, "bm_combo_top"))).abs() <= 1.5e-4,
                "{id}: bm_combo {}",
                top.bm25_combo
            );
            assert!(
                (top.cosine - as_number(field(expected, "cosine_top"))).abs() <= 1.5e-4,
                "{id}: cosine {}",
                top.cosine
            );
            assert_eq!(
                sneck_pick::semantic::shape_cue(&prompt),
                as_number(field(expected, "shape_cue")),
                "{id}: shape cue"
            );
        }
        let picked = ranked
            .first()
            .filter(|top| top.fire > sneck_pick::semantic::THRESH_STRICT)
            .map(|p| names[p.skill_id].to_owned());
        let want_pick = match field(expected, "pick_strict") {
            JsonValue::Null => None,
            other => Some(as_str(other).to_owned()),
        };
        assert_eq!(picked, want_pick, "{id}: strict pick");
        checked += 1;
    }
    assert_eq!(checked, 30, "all golden cases present");
}
