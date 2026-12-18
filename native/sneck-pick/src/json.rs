//! A small strict JSON reader for hook input, plus a JSON string writer.
//!
//! Only the top-level `prompt`, `session_id` and `agent_id` string values are
//! captured.
//! Everything else is validated and skipped. The skip path is iterative with
//! an explicit stack bounded by [`MAX_DEPTH`], so deeply nested input cannot
//! overflow the call stack. Duplicate top-level keys: the last occurrence
//! wins, including when the last occurrence is not a string (it clears any
//! earlier string). A `prompt` or `session_id` nested inside another value
//! is never captured.
//!
//! One deliberate leniency: a single leading UTF-8 byte order mark is
//! accepted, because some Windows tools emit one and agents should not lose
//! a prompt for it. Invalid UTF-8 anywhere makes the whole input invalid.

/// Maximum hook JSON size in bytes (4 MiB).
pub const MAX_INPUT_BYTES: usize = 4 * 1024 * 1024;
/// Maximum captured prompt length in characters. This must cover
/// the whole 4 MiB stdin: the reference shape cue scans the entire
/// prompt for action verbs (only its extraction step truncates to
/// 1,000,000 chars), so capturing less would change picks for
/// prompts with a verb past the cap.
pub const MAX_PROMPT_CHARS: usize = 4 * 1024 * 1024;
/// Maximum nesting depth of a skipped value.
pub const MAX_DEPTH: usize = 128;

const BOM: [u8; 3] = [0xEF, 0xBB, 0xBF];

/// The three fields the hook uses.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct HookFields {
    pub prompt: Option<String>,
    pub session_id: Option<String>,
    pub agent_id: Option<String>,
}

/// Parses hook JSON bytes. Returns `None` on any invalid input; never panics.
#[must_use]
pub fn parse_hook_fields(input: &[u8]) -> Option<HookFields> {
    if input.len() > MAX_INPUT_BYTES {
        return None;
    }
    let mut parser = Parser {
        bytes: input,
        pos: 0,
    };
    if parser.bytes.starts_with(&BOM) {
        parser.pos += BOM.len();
    }
    // JSON text is Unicode: invalid UTF-8 anywhere is invalid JSON.
    std::str::from_utf8(&parser.bytes[parser.pos..]).ok()?;
    parser.skip_ws();
    parser.expect(b'{')?;
    let mut fields = HookFields::default();
    parser.skip_ws();
    if parser.consume_if(b'}') {
        parser.finish()?;
        return Some(fields);
    }
    loop {
        parser.skip_ws();
        let key = parser.parse_string()?;
        parser.skip_ws();
        parser.expect(b':')?;
        parser.skip_ws();
        let captured = if parser.peek() == Some(b'"') {
            if key == "prompt" {
                Some(parser.parse_string_limited(MAX_PROMPT_CHARS)?)
            } else {
                Some(parser.parse_string()?)
            }
        } else {
            parser.skip_value()?;
            None
        };
        match key.as_str() {
            "prompt" => fields.prompt = captured,
            "session_id" => fields.session_id = captured,
            "agent_id" => fields.agent_id = captured,
            _ => {}
        }
        parser.skip_ws();
        if parser.consume_if(b',') {
            continue;
        }
        if parser.consume_if(b'}') {
            break;
        }
        return None;
    }
    parser.finish()?;
    Some(fields)
}

struct Parser<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl Parser<'_> {
    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn consume_if(&mut self, byte: u8) -> bool {
        if self.peek() == Some(byte) {
            self.pos += 1;
            true
        } else {
            false
        }
    }

    fn expect(&mut self, byte: u8) -> Option<()> {
        if self.consume_if(byte) {
            Some(())
        } else {
            None
        }
    }

    fn finish(&mut self) -> Option<()> {
        self.skip_ws();
        if self.pos == self.bytes.len() {
            Some(())
        } else {
            None
        }
    }

    fn skip_ws(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.pos += 1;
        }
    }

    /// Length of the UTF-8 sequence starting with `lead`, or 0 if the lead
    /// byte cannot start a sequence. The slice itself is validated by the
    /// caller with `from_utf8` on exactly this many bytes.
    fn utf8_len(lead: u8) -> usize {
        match lead {
            0x00..=0x7F => 1,
            0xC2..=0xDF => 2,
            0xE0..=0xEF => 3,
            0xF0..=0xF4 => 4,
            _ => 0,
        }
    }

    fn decode_char(&self, at: usize) -> Option<(char, usize)> {
        let lead = *self.bytes.get(at)?;
        let len = Self::utf8_len(lead);
        if len == 0 {
            return None;
        }
        let slice = self.bytes.get(at..at.checked_add(len)?)?;
        let text = std::str::from_utf8(slice).ok()?;
        let ch = text.chars().next()?;
        if ch.len_utf8() != len {
            return None;
        }
        Some((ch, len))
    }

    fn read_hex4(&mut self) -> Option<u32> {
        let mut value: u32 = 0;
        for _ in 0..4 {
            let byte = *self.bytes.get(self.pos)?;
            self.pos += 1;
            let digit = match byte {
                b'0'..=b'9' => u32::from(byte - b'0'),
                b'a'..=b'f' => u32::from(byte - b'a') + 10,
                b'A'..=b'F' => u32::from(byte - b'A') + 10,
                _ => return None,
            };
            value = value * 16 + digit;
        }
        Some(value)
    }

    /// Parses a `\uXXXX` escape (the `\u` is consumed by the caller check)
    /// including surrogate pairing. On entry `self.pos` is just past `u`.
    fn parse_unicode_escape(&mut self) -> Option<char> {
        let first = self.read_hex4()?;
        if (0xD800..0xDC00).contains(&first) {
            // High surrogate: a low-surrogate escape must follow.
            if self.bytes.get(self.pos) != Some(&b'\\')
                || self.bytes.get(self.pos + 1) != Some(&b'u')
            {
                return None;
            }
            self.pos += 2;
            let second = self.read_hex4()?;
            if !(0xDC00..0xE000).contains(&second) {
                return None;
            }
            let combined = 0x10000 + ((first - 0xD800) << 10) + (second - 0xDC00);
            char::from_u32(combined)
        } else if (0xDC00..0xE000).contains(&first) {
            None // lone low surrogate
        } else {
            char::from_u32(first)
        }
    }

    fn parse_string(&mut self) -> Option<String> {
        self.parse_string_limited(usize::MAX)
    }

    /// Parses a string, capturing at most `max_chars` decoded
    /// characters (validation of the whole string continues past the
    /// cap). The hook prompt uses this with the reference extraction
    /// cap: scoring provably cannot change (see CONTRACT.md).
    fn parse_string_limited(&mut self, max_chars: usize) -> Option<String> {
        let mut out = String::new();
        self.scan_string(Some(&mut out), max_chars)?;
        Some(out)
    }

    /// Validates and skips a string without allocating the decoded value.
    fn skip_string(&mut self) -> Option<()> {
        self.scan_string(None, 0)
    }

    /// One string scanner for both paths: validates escapes (including
    /// surrogate pairs) and captures the decoded value when `out` is set.
    fn scan_string(&mut self, mut out: Option<&mut String>, max_chars: usize) -> Option<()> {
        let mut captured = 0usize;
        self.expect(b'"')?;
        loop {
            let byte = *self.bytes.get(self.pos)?;
            match byte {
                b'"' => {
                    self.pos += 1;
                    return Some(());
                }
                b'\\' => {
                    self.pos += 1;
                    let esc = *self.bytes.get(self.pos)?;
                    self.pos += 1;
                    let ch = match esc {
                        b'"' => '"',
                        b'\\' => '\\',
                        b'/' => '/',
                        b'b' => '\u{8}',
                        b'f' => '\u{c}',
                        b'n' => '\n',
                        b'r' => '\r',
                        b't' => '\t',
                        b'u' => self.parse_unicode_escape()?,
                        _ => return None,
                    };
                    if let Some(out) = out.as_deref_mut()
                        && captured < max_chars
                    {
                        out.push(ch);
                        captured += 1;
                    }
                }
                0x00..=0x1F => return None,
                _ => {
                    let (ch, len) = self.decode_char(self.pos)?;
                    if let Some(out) = out.as_deref_mut()
                        && captured < max_chars
                    {
                        out.push(ch);
                        captured += 1;
                    }
                    self.pos += len;
                }
            }
        }
    }

    fn skip_literal(&mut self, literal: &[u8]) -> Option<()> {
        if self.bytes.get(self.pos..self.pos + literal.len()) == Some(literal) {
            self.pos += literal.len();
            Some(())
        } else {
            None
        }
    }

    fn skip_number(&mut self) -> Option<()> {
        let _ = self.consume_if(b'-');
        match self.peek()? {
            b'0' => {
                self.pos += 1;
            }
            b'1'..=b'9' => {
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.pos += 1;
                }
            }
            _ => return None,
        }
        if self.consume_if(b'.') {
            if !matches!(self.peek(), Some(b'0'..=b'9')) {
                return None;
            }
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.pos += 1;
            }
        }
        if matches!(self.peek(), Some(b'e' | b'E')) {
            self.pos += 1;
            let _ = self.consume_if(b'+') || self.consume_if(b'-');
            if !matches!(self.peek(), Some(b'0'..=b'9')) {
                return None;
            }
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.pos += 1;
            }
        }
        Some(())
    }

    /// Skips one complete JSON value, iteratively. `stack` holds the open
    /// containers (`b'{'` or `b'['`); its length is the current depth.
    fn skip_value(&mut self) -> Option<()> {
        let mut stack: Vec<u8> = Vec::new();
        let mut expecting_value = true;
        loop {
            if expecting_value {
                self.skip_ws();
                match self.peek()? {
                    b'{' => {
                        self.pos += 1;
                        if stack.len() >= MAX_DEPTH {
                            return None;
                        }
                        stack.push(b'{');
                        self.skip_ws();
                        if self.consume_if(b'}') {
                            stack.pop();
                            expecting_value = false;
                        } else {
                            self.skip_string()?;
                            self.skip_ws();
                            self.expect(b':')?;
                            // expecting_value stays true
                        }
                    }
                    b'[' => {
                        self.pos += 1;
                        if stack.len() >= MAX_DEPTH {
                            return None;
                        }
                        stack.push(b'[');
                        self.skip_ws();
                        if self.consume_if(b']') {
                            stack.pop();
                            expecting_value = false;
                        } else {
                            // expecting_value stays true
                        }
                    }
                    b'"' => {
                        self.skip_string()?;
                        expecting_value = false;
                    }
                    b't' => {
                        self.skip_literal(b"true")?;
                        expecting_value = false;
                    }
                    b'f' => {
                        self.skip_literal(b"false")?;
                        expecting_value = false;
                    }
                    b'n' => {
                        self.skip_literal(b"null")?;
                        expecting_value = false;
                    }
                    b'-' | b'0'..=b'9' => {
                        self.skip_number()?;
                        expecting_value = false;
                    }
                    _ => return None,
                }
            } else {
                // A value is complete. If no container is open we are done;
                // otherwise consume a separator or the container's closer.
                let Some(top) = stack.last().copied() else {
                    return Some(());
                };
                self.skip_ws();
                match (top, self.peek()?) {
                    (_, b',') => {
                        self.pos += 1;
                        if top == b'{' {
                            self.skip_ws();
                            self.skip_string()?;
                            self.skip_ws();
                            self.expect(b':')?;
                        }
                        expecting_value = true;
                    }
                    (b'{', b'}') | (b'[', b']') => {
                        self.pos += 1;
                        stack.pop();
                        // The closed container is itself a completed value
                        // for its parent: stay in the completed state.
                    }
                    _ => return None,
                }
            }
        }
    }
}

/// Outcome of feeding more stdin bytes to [`BraceScanner`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BraceStatus {
    /// The top-level object has not closed yet.
    Incomplete,
    /// The top-level object closed at this absolute byte offset
    /// (exclusive end). Reading can stop here; trailing bytes are not
    /// part of the JSON object.
    Complete(usize),
    /// The first non-whitespace byte is not `{`: this is not a JSON
    /// object at all, and reading more cannot change that.
    NotObject,
}

/// Incremental scanner that finds the end of the top-level JSON object in
/// a byte stream without waiting for end of file. Some hosts leave the
/// hook's stdin open after writing the object, so reading to EOF would
/// hang until the deadline. The scanner is only a brace counter that
/// respects strings and escapes; all validation still happens in
/// [`parse_hook_fields`] on the sliced bytes.
#[derive(Debug, Default)]
pub struct BraceScanner {
    started: bool,
    depth: usize,
    in_string: bool,
    escaped: bool,
    bom_pos: usize,
}

impl BraceScanner {
    #[must_use]
    pub fn new() -> BraceScanner {
        BraceScanner::default()
    }

    /// Feeds `bytes` (starting at absolute offset `offset` in the
    /// stream) and reports the status after the last byte.
    pub fn feed(&mut self, bytes: &[u8], offset: usize) -> BraceStatus {
        const BOM_BYTES: [u8; 3] = [0xEF, 0xBB, 0xBF];
        for (i, &byte) in bytes.iter().enumerate() {
            if !self.started {
                if self.bom_pos < 3 {
                    if byte == BOM_BYTES[self.bom_pos] {
                        self.bom_pos += 1;
                        continue;
                    }
                    if self.bom_pos > 0 {
                        return BraceStatus::NotObject;
                    }
                    self.bom_pos = 3;
                }
                match byte {
                    b' ' | b'\t' | b'\n' | b'\r' => continue,
                    b'{' => {
                        self.started = true;
                        self.depth = 1;
                    }
                    _ => return BraceStatus::NotObject,
                }
                continue;
            }
            if self.in_string {
                if self.escaped {
                    self.escaped = false;
                } else if byte == b'\\' {
                    self.escaped = true;
                } else if byte == b'"' {
                    self.in_string = false;
                }
            } else {
                match byte {
                    b'"' => {
                        self.in_string = true;
                    }
                    b'{' | b'[' => {
                        self.depth += 1;
                    }
                    b'}' | b']' => {
                        self.depth -= 1;
                        if self.depth == 0 {
                            return BraceStatus::Complete(offset + i + 1);
                        }
                    }
                    _ => {}
                }
            }
        }
        BraceStatus::Incomplete
    }
}

/// A parsed JSON value, for the one place that needs more than the hook
/// fields: agent settings files. Numbers keep no value (the settings
/// readers only need to know a number was there); duplicate object keys
/// are rejected at every level, matching the Python loaders'
/// `unique_keys` behaviour.
#[derive(Debug, Clone, PartialEq)]
pub enum JsonValue {
    Null,
    Bool(bool),
    Number,
    Str(String),
    Array(Vec<JsonValue>),
    Object(Vec<(String, JsonValue)>),
}

/// Parses a complete JSON document. `None` on any invalid input, oversize
/// input, nesting beyond [`MAX_DEPTH`], or a duplicate object key. A
/// leading UTF-8 byte order mark is accepted, as for hook input.
#[must_use]
pub fn parse_json_value(input: &[u8]) -> Option<JsonValue> {
    if input.len() > MAX_INPUT_BYTES {
        return None;
    }
    let mut parser = Parser {
        bytes: input,
        pos: 0,
    };
    if parser.bytes.starts_with(&BOM) {
        parser.pos += BOM.len();
    }
    std::str::from_utf8(&parser.bytes[parser.pos..]).ok()?;
    let value = parser.parse_value(0)?;
    parser.finish()?;
    Some(value)
}

impl Parser<'_> {
    fn parse_value(&mut self, depth: usize) -> Option<JsonValue> {
        if depth > MAX_DEPTH {
            return None;
        }
        self.skip_ws();
        match self.peek()? {
            b'{' => {
                self.pos += 1;
                let mut object: Vec<(String, JsonValue)> = Vec::new();
                let mut seen: std::collections::HashSet<String> = std::collections::HashSet::new();
                self.skip_ws();
                if self.consume_if(b'}') {
                    return Some(JsonValue::Object(object));
                }
                loop {
                    self.skip_ws();
                    let key = self.parse_string()?;
                    if !seen.insert(key.clone()) {
                        return None;
                    }
                    self.skip_ws();
                    self.expect(b':')?;
                    let value = self.parse_value(depth + 1)?;
                    object.push((key, value));
                    self.skip_ws();
                    if self.consume_if(b',') {
                        continue;
                    }
                    if self.consume_if(b'}') {
                        break;
                    }
                    return None;
                }
                Some(JsonValue::Object(object))
            }
            b'[' => {
                self.pos += 1;
                let mut array: Vec<JsonValue> = Vec::new();
                self.skip_ws();
                if self.consume_if(b']') {
                    return Some(JsonValue::Array(array));
                }
                loop {
                    array.push(self.parse_value(depth + 1)?);
                    self.skip_ws();
                    if self.consume_if(b',') {
                        continue;
                    }
                    if self.consume_if(b']') {
                        break;
                    }
                    return None;
                }
                Some(JsonValue::Array(array))
            }
            b'"' => Some(JsonValue::Str(self.parse_string()?)),
            b't' => {
                self.skip_literal(b"true")?;
                Some(JsonValue::Bool(true))
            }
            b'f' => {
                self.skip_literal(b"false")?;
                Some(JsonValue::Bool(false))
            }
            b'n' => {
                self.skip_literal(b"null")?;
                Some(JsonValue::Null)
            }
            b'-' | b'0'..=b'9' => {
                self.skip_number()?;
                Some(JsonValue::Number)
            }
            _ => None,
        }
    }
}

/// Appends `value` to `out` as a quoted JSON string. Non-ASCII characters
/// are written as raw UTF-8; only `"` and `\` and control characters below
/// U+0020 are escaped.
pub fn write_json_string(out: &mut Vec<u8>, value: &str) {
    out.push(b'"');
    for ch in value.chars() {
        match ch {
            '"' => out.extend_from_slice(b"\\\""),
            '\\' => out.extend_from_slice(b"\\\\"),
            '\n' => out.extend_from_slice(b"\\n"),
            '\r' => out.extend_from_slice(b"\\r"),
            '\t' => out.extend_from_slice(b"\\t"),
            '\u{8}' => out.extend_from_slice(b"\\b"),
            '\u{c}' => out.extend_from_slice(b"\\f"),
            c if (c as u32) < 0x20 => {
                out.extend_from_slice(format!("\\u{:04x}", c as u32).as_bytes());
            }
            c => {
                let mut buf = [0u8; 4];
                out.extend_from_slice(c.encode_utf8(&mut buf).as_bytes());
            }
        }
    }
    out.push(b'"');
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fields(input: &[u8]) -> HookFields {
        parse_hook_fields(input).expect("valid input")
    }

    #[test]
    fn captures_top_level_prompt_and_session() {
        let f = fields(br#"{"session_id":"abc","prompt":"hello world","agent_id":"sub-1"}"#);
        assert_eq!(f.prompt.as_deref(), Some("hello world"));
        assert_eq!(f.session_id.as_deref(), Some("abc"));
        assert_eq!(f.agent_id.as_deref(), Some("sub-1"));
        // A nested agent_id is not the top-level one.
        let f = fields(br#"{"outer":{"agent_id":"wrong"},"agent_id":"right"}"#);
        assert_eq!(f.agent_id.as_deref(), Some("right"));
    }

    #[test]
    fn nested_prompt_is_not_captured() {
        let f = fields(br#"{"outer":{"prompt":"wrong"},"prompt":"right"}"#);
        assert_eq!(f.prompt.as_deref(), Some("right"));
        let f = fields(br#"{"outer":{"prompt":"wrong"}}"#);
        assert_eq!(f.prompt, None);
    }

    #[test]
    fn duplicate_keys_last_wins() {
        let f = fields(br#"{"prompt":"first","prompt":"second"}"#);
        assert_eq!(f.prompt.as_deref(), Some("second"));
        // A later non-string clears an earlier string.
        let f = fields(br#"{"prompt":"first","prompt":42}"#);
        assert_eq!(f.prompt, None);
    }

    #[test]
    fn escapes_and_surrogate_pairs() {
        let f = fields(r#"{"prompt":"a\"b\\c\/d\be\ff\ng\rh\tiA😀"}"#.as_bytes());
        assert_eq!(
            f.prompt.as_deref(),
            Some("a\"b\\c/d\u{8}e\u{c}f\ng\rh\tiA😀")
        );
        let f = fields("{\"prompt\":\"caf\\u00e9\"}".as_bytes());
        assert_eq!(f.prompt.as_deref(), Some("café"));
    }

    #[test]
    fn lone_surrogates_are_rejected() {
        assert!(parse_hook_fields(br#"{"prompt":"\ud800x"}"#).is_none());
        assert!(parse_hook_fields(br#"{"prompt":"\udc00"}"#).is_none());
        assert!(parse_hook_fields(br#"{"prompt":"\ud800\u0041"}"#).is_none());
        assert!(parse_hook_fields(br#"{"nested":"\ud800"}"#).is_none());
    }

    #[test]
    fn raw_unicode_and_emoji() {
        let f = fields("{\"prompt\":\"héllo 🌍 ünïcode\"}".as_bytes());
        assert_eq!(f.prompt.as_deref(), Some("héllo 🌍 ünïcode"));
    }

    #[test]
    fn invalid_inputs_are_none_not_panic() {
        let cases: &[&[u8]] = &[
            b"",
            b"   ",
            b"{}",
            b"[]",
            b"{",
            br#"{"prompt":"unterminated}"#,
            br#"{"prompt":}"#,
            br#"{"prompt":"ok"} trailing"#,
            b"{\"prompt\":\"bad\x01control\"}",
            b"{\"prompt\":\"bad\xffutf8\"}",
            br#"{"prompt":"bad\qescape"}"#,
            br#"{"prompt":"bad\u00g0"}"#,
            br#"{"prompt":tru}"#,
            br#"{"prompt":01}"#,
            br#"{"prompt":1.}"#,
            br#"{"prompt" "missing colon"}"#,
            br#"{"prompt":"ok",}"#,
            br#"{prompt:"no quotes"}"#,
            b"\xff\xfe{}",
        ];
        for case in cases {
            // {} is the one valid case with no fields.
            let got = parse_hook_fields(case);
            if *case == b"{}" {
                assert_eq!(got, Some(HookFields::default()));
            } else {
                assert_eq!(got, None, "case: {:?}", String::from_utf8_lossy(case));
            }
        }
    }

    #[test]
    fn bom_is_accepted_and_crlf_whitespace() {
        let mut input = vec![0xEF, 0xBB, 0xBF];
        input.extend_from_slice(b"{\r\n\"prompt\": \" spaced \"\r\n}");
        let f = fields(&input);
        assert_eq!(f.prompt.as_deref(), Some(" spaced "));
    }

    #[test]
    fn keys_with_escapes_match() {
        // "prom\u0070t" is the key "prompt" after decoding.
        let f = fields(br#"{"prom\u0070t":"decoded key"}"#);
        assert_eq!(f.prompt.as_deref(), Some("decoded key"));
    }

    #[test]
    fn numbers_literals_and_deep_nesting_skip() {
        let f = fields(br#"{"a":-12.5e+10,"b":[true,false,null,{"c":[]}],"prompt":"x"}"#);
        assert_eq!(f.prompt.as_deref(), Some("x"));
        // Exactly at the depth limit is fine; beyond it is rejected.
        let ok = format!(
            "{{\"a\":{}1{}}}",
            "[".repeat(MAX_DEPTH - 1),
            "]".repeat(MAX_DEPTH - 1)
        );
        assert!(parse_hook_fields(ok.as_bytes()).is_some());
        let deep = format!(
            "{{\"a\":{}1{}}}",
            "[".repeat(MAX_DEPTH + 5),
            "]".repeat(MAX_DEPTH + 5)
        );
        assert!(parse_hook_fields(deep.as_bytes()).is_none());
    }

    #[test]
    fn prompt_capture_covers_whole_input() {
        // Item 9: the cap must cover the whole 4 MiB stdin (the
        // shape cue scans the full prompt), so a 1.5M-char prompt is
        // captured in full, not truncated at the extraction limit.
        let long = "word ".repeat(300_000); // 1.5M chars
        let input = format!("{{\"prompt\":\"{long}\",\"session_id\":\"s\"}}");
        let f = fields(input.as_bytes());
        let captured = f.prompt.expect("prompt");
        assert_eq!(captured.chars().count(), 1_500_000);
        assert_eq!(f.session_id.as_deref(), Some("s"));
    }

    #[test]
    fn oversize_input_is_rejected() {
        let mut input = br#"{"prompt":""}"#.to_vec();
        input.resize(MAX_INPUT_BYTES + 1, b'x');
        assert!(parse_hook_fields(&input).is_none());
    }

    #[test]
    fn brace_scanner_finds_object_end() {
        let mut scanner = BraceScanner::new();
        let first = b"  {\"a\":";
        assert_eq!(scanner.feed(first, 0), BraceStatus::Incomplete);
        let second = b" [1, {\"b\": \"x\\";
        assert_eq!(scanner.feed(second, first.len()), BraceStatus::Incomplete);
        let third = b"\"y\"}]}";
        assert_eq!(
            scanner.feed(third, first.len() + second.len()),
            BraceStatus::Complete(first.len() + second.len() + third.len())
        );
        // The closing brace of the top-level object ends it; the rest of
        // the chunk is trailing data the reader must ignore.
        let mut scanner = BraceScanner::new();
        let input = b"{\"prompt\":\"make a } pdf\"} trailing { junk";
        assert_eq!(scanner.feed(input, 0), BraceStatus::Complete(25));
        // Escaped quotes and braces inside strings do not close anything.
        let mut scanner = BraceScanner::new();
        let input = br#"{"prompt":"a\"}b"}"#;
        assert_eq!(scanner.feed(input, 0), BraceStatus::Complete(input.len()));
        // BOM and whitespace before the object.
        let mut scanner = BraceScanner::new();
        assert_eq!(
            scanner.feed(b"\xef\xbb\xbf\n {}", 0),
            BraceStatus::Complete(7)
        );
        // Not an object.
        let mut scanner = BraceScanner::new();
        assert_eq!(scanner.feed(b"hello", 0), BraceStatus::NotObject);
        let mut scanner = BraceScanner::new();
        assert_eq!(scanner.feed(b"[1,2]", 0), BraceStatus::NotObject);
        // Split feeds keep state across chunk boundaries.
        let mut scanner = BraceScanner::new();
        assert_eq!(scanner.feed(b"{\"a\":\"x\\", 0), BraceStatus::Incomplete);
        assert_eq!(scanner.feed(b"\"y\"}", 8), BraceStatus::Complete(12));
    }

    #[test]
    fn writer_escapes_round_trip() {
        let original = "quote\" back\\ newline\n tab\t bell\u{7} emoji 😀";
        let mut encoded = Vec::new();
        write_json_string(&mut encoded, original);
        let wrapped = format!("{{\"prompt\":{}}}", String::from_utf8(encoded).unwrap());
        let f = fields(wrapped.as_bytes());
        assert_eq!(f.prompt.as_deref(), Some(original));
        let mut plain = Vec::new();
        write_json_string(&mut plain, "plain");
        assert_eq!(plain.as_slice(), b"\"plain\"");
    }

    /// Tiny deterministic PRNG (no crates) for mutation feeding.
    struct Rng(u64);
    impl Rng {
        // The cast below is safe: the value is reduced modulo `bound` first,
        // and `bound` is a length that already fits in memory.
        #[allow(clippy::cast_possible_truncation)]
        fn below(&mut self, bound: usize) -> usize {
            (self.next() % bound as u64) as usize
        }
        fn byte(&mut self) -> u8 {
            self.next().to_le_bytes()[0]
        }
        fn next(&mut self) -> u64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            self.0
        }
    }

    #[test]
    fn mutation_never_panics() {
        let seed: &[u8] = r#"{"session_id":"s-1","prompt":"héllo 😀 \u00e9 \ud83d\ude00","n":{"a":[1,2.5e2,true,null]}}"#.as_bytes();
        let mut rng = Rng(0x9E37_79B9_7F4A_7C15);
        for _ in 0..200_000 {
            let mut mutated = seed.to_vec();
            let edits = 1 + rng.below(8);
            for _ in 0..edits {
                match rng.next() % 4 {
                    0 if !mutated.is_empty() => {
                        let i = rng.below(mutated.len());
                        mutated[i] = rng.byte();
                    }
                    1 if !mutated.is_empty() => {
                        let i = rng.below(mutated.len());
                        mutated.remove(i);
                    }
                    2 => {
                        let i = rng.below(mutated.len() + 1);
                        mutated.insert(i, rng.byte());
                    }
                    _ => {
                        mutated.truncate(rng.below(mutated.len() + 1));
                    }
                }
            }
            let _ = parse_hook_fields(&mutated);
        }
    }

    #[test]
    fn random_bytes_never_panic() {
        let alphabet: &[u8] = b"{}[]\",:0123456789truefalsn.\\u \t\n\r\x00\xff\xc3\xa9";
        let mut rng = Rng(0xD1B5_4A32_D192_ED03);
        for _ in 0..100_000 {
            let len = rng.below(128);
            let mut input = Vec::with_capacity(len);
            for _ in 0..len {
                input.push(alphabet[rng.below(alphabet.len())]);
            }
            let _ = parse_hook_fields(&input);
        }
    }
}
