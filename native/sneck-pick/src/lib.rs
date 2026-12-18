#![forbid(unsafe_code)]
//! sneck-pick library: strict hook-JSON parsing, a single-file index
//! container, the frozen rankB semantic ranker over per-skill entries,
//! and the per-session suggestion log. The binary in `main.rs` is a
//! thin wrapper; everything testable lives here.

pub mod build;
pub mod frontmatter;
pub mod index;
pub mod json;
pub mod rank;
pub mod roots;
pub mod semantic;
pub mod session;
pub mod settings;

/// A one-second style deadline: an instant after which loops in scanning,
/// reading and ranking give up silently. The hook also runs a watchdog
/// thread for the reads a deadline check cannot interrupt.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Deadline(std::time::Instant);

impl Deadline {
    #[must_use]
    pub fn after(duration: std::time::Duration) -> Deadline {
        Deadline(std::time::Instant::now() + duration)
    }

    /// True when the deadline has passed.
    #[must_use]
    pub fn expired(&self) -> bool {
        std::time::Instant::now() >= self.0
    }

    /// Time left until the deadline (zero once expired).
    #[must_use]
    pub fn remaining(&self) -> std::time::Duration {
        self.0.saturating_duration_since(std::time::Instant::now())
    }

    /// True while there is still time. Loops call this between items.
    #[must_use]
    pub fn check(&self) -> bool {
        !self.expired()
    }

    /// The earlier of two deadlines.
    #[must_use]
    pub fn earliest(self, other: Deadline) -> Deadline {
        if self.0 <= other.0 { self } else { other }
    }
}

/// True when `SNECK_PICK_DEBUG=1` is set. This is the only way the hook
/// writes anything to stderr.
#[must_use]
pub fn debug_enabled() -> bool {
    std::env::var_os("SNECK_PICK_DEBUG").is_some_and(|v| v == "1")
}

/// Writes a diagnostic reason to stderr, but only in debug mode. Uses a
/// fallible write and ignores the result: `eprintln!` would panic on a
/// closed stderr, and a diagnostic must never take the hook down.
pub fn debug_log(message: &str) {
    if debug_enabled() {
        use std::io::Write;
        let mut stderr = std::io::stderr().lock();
        let _ = writeln!(stderr, "sneck-pick: {message}");
        let _ = stderr.flush();
    }
}
