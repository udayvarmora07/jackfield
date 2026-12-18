//! Binary harness driver for `tools/compare.py`.
//!
//! No-ops during ordinary `cargo test`. When `SNECK_RANKB_HARNESS_INPUT`
//! names a file, it reads skills+prompts in the compare harness's
//! little-endian binary format, runs the production Rust path
//! (per-skill entries in the single-file index, ranked lazily in
//! place), and writes ranked scores to
//! `SNECK_RANKB_HARNESS_OUTPUT`:
//!
//! input:  u32 magic `0x314B4852` · u32 `skill_count` · u32 `prompt_count`
//!         per skill: u32+bytes name, description, body (UTF-8)
//!         per prompt: u32+bytes
//! output: u32 `prompt_count`
//!         per prompt: i64 `pick_id` · f64 shape · u32 `ranked_count`
//!           per ranked skill: u32 `skill_id` · f64 score · f64 `bm_combo`
//!             · f64 `bm_desc` · f64 cosine · f64 fire

use sneck_pick::semantic::{Model, SkillInput, build_skill, rank_lazy_with_deadline, shape_cue};

struct Cursor<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> Cursor<'a> {
    fn take(&mut self, count: usize) -> &'a [u8] {
        let end = self.pos + count;
        let out = self
            .bytes
            .get(self.pos..end)
            .expect("harness input truncated");
        self.pos = end;
        out
    }

    fn u32le(&mut self) -> u32 {
        let raw = self.take(4);
        u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]])
    }

    fn text(&mut self) -> String {
        let len = self.u32le() as usize;
        let raw = self.take(len);
        String::from_utf8(raw.to_vec()).expect("harness input is UTF-8")
    }
}

fn push_u32(out: &mut Vec<u8>, value: u32) {
    out.extend_from_slice(&value.to_le_bytes());
}

fn push_f64(out: &mut Vec<u8>, value: f64) {
    out.extend_from_slice(&value.to_le_bytes());
}

#[test]
fn harness_main() {
    let Ok(input_path) = std::env::var("SNECK_RANKB_HARNESS_INPUT") else {
        return;
    };
    let output_path = std::env::var("SNECK_RANKB_HARNESS_OUTPUT")
        .expect("SNECK_RANKB_HARNESS_OUTPUT set with input");
    let bytes = std::fs::read(&input_path).expect("read harness input");
    let mut cursor = Cursor {
        bytes: &bytes,
        pos: 0,
    };
    assert_eq!(cursor.u32le(), 0x314B_4852, "harness magic");
    let skill_count = cursor.u32le() as usize;
    let prompt_count = cursor.u32le() as usize;
    let mut owned: Vec<(String, String, String)> = Vec::with_capacity(skill_count);
    for _ in 0..skill_count {
        let name = cursor.text();
        let description = cursor.text();
        let body = cursor.text();
        owned.push((name, description, body));
    }
    let mut prompts: Vec<String> = Vec::with_capacity(prompt_count);
    for _ in 0..prompt_count {
        prompts.push(cursor.text());
    }

    let model = Model::embedded().expect("embedded model");
    owned.sort_by(|a, b| a.0.cmp(&b.0));
    let skills: Vec<SkillInput<'_>> = owned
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
    let payloads: Vec<&[u8]> = index
        .entries()
        .iter()
        .enumerate()
        .map(|(i, _)| index.payload(i).expect("payload"))
        .collect();

    let mut out: Vec<u8> = Vec::new();
    push_u32(
        &mut out,
        u32::try_from(prompt_count).expect("prompt count fits u32"),
    );
    for prompt in &prompts {
        let ranked = rank_lazy_with_deadline(model, &payloads, &names, prompt, None).expect("rank");
        let picked = ranked
            .first()
            .filter(|top| top.fire > sneck_pick::semantic::THRESH_STRICT);
        let pick_id: i64 = picked.map_or(-1, |p| {
            i64::try_from(p.skill_id).expect("skill id fits i64")
        });
        out.extend_from_slice(&pick_id.to_le_bytes());
        push_f64(&mut out, shape_cue(prompt));
        push_u32(
            &mut out,
            u32::try_from(ranked.len()).expect("ranked count fits u32"),
        );
        for entry in &ranked {
            push_u32(
                &mut out,
                u32::try_from(entry.skill_id).expect("skill id fits u32"),
            );
            push_f64(&mut out, entry.score);
            push_f64(&mut out, entry.bm25_combo);
            push_f64(&mut out, entry.bm25_desc);
            push_f64(&mut out, entry.cosine);
            push_f64(&mut out, entry.fire);
        }
    }
    std::fs::write(&output_path, out).expect("write harness output");
}
