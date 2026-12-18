//! Compile-time source hash for the index model version: hashes the
//! Rust sources that define preprocessing and scoring (tokenisation,
//! extraction, frontmatter reading, scanning rules) so any change to
//! them invalidates previously written indexes via `MODEL_VERSION`
//! in `src/index.rs`. The hash algorithm matches `hash64` in
//! `src/index.rs` (word-at-a-time FNV-1a mix; splitmix finalizer is
//! applied by the consumer).

use std::path::PathBuf;

const SOURCES: &[&str] = &[
    "build.rs",
    "src/semantic.rs",
    "src/semantic/tables.rs",
    "src/frontmatter.rs",
    "src/build.rs",
];

fn mix(mut hash: u64, bytes: &[u8]) -> u64 {
    for chunk in bytes.chunks(8) {
        let mut padded = [0u8; 8];
        padded[..chunk.len()].copy_from_slice(chunk);
        hash ^= u64::from_le_bytes(padded);
        hash = hash.wrapping_mul(0x0000_0100_0000_01B3);
    }
    hash
}

fn main() {
    let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let mut hash: u64 = 0xCBF2_9CE4_8422_2325;
    for source in SOURCES {
        let path = manifest.join(source);
        println!("cargo:rerun-if-changed={}", path.display());
        let bytes = std::fs::read(&path)
            .unwrap_or_else(|e| panic!("cannot read {source} for source hash: {e}"));
        hash = mix(hash, &bytes);
        hash = mix(hash, &(bytes.len() as u64).to_le_bytes());
    }
    println!("cargo::rustc-env=SNECK_SEMANTIC_SOURCE_HASH={hash:016x}");
}
