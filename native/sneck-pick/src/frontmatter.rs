//! SKILL.md frontmatter reading, mirroring `skillsmgr/frontmatter.py` in
//! the Python product: the same YAML subset, the same limits (512 Ki chars
//! per document, 200 keys, 200 collection items, 16 Ki chars per scalar,
//! depth 64), the same coercions (`true`/`yes`/`on` to bool, `false`/`no`/
//! `off` to bool, `null`/`~` to null, everything else stays a string), the
//! same block scalars (literal `|`, folded `>`, chomping indicators,
//! explicit indentation), quoted strings, flow collections, comments, and
//! duplicate-key rejection. Where the Python parser raises, this returns
//! `None` and the scanner skips the skill.
//!
//! Only three fields drive the picker: `name`, `description`, and
//! `disable-model-invocation` (true only when the parsed value is the
//! boolean true, exactly as the Python side checks it). The body after the
//! closing marker is returned for indexing. A document with no leading
//! `---` marker parses as no fields, which the scanner then skips for
//! missing required fields, matching the Python loader's gaps rule.

const MAX_DOCUMENT_CHARS: usize = 512 * 1024;
const MAX_KEYS: usize = 200;
const MAX_COLLECTION_ITEMS: usize = 200;
const MAX_SCALAR_LENGTH: usize = 16 * 1024;
const MAX_NESTING_DEPTH: usize = 64;

/// A parsed frontmatter value, mirroring the Python parser's types.
#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Null,
    Bool(bool),
    Str(String),
    List(Vec<Value>),
    Map(Vec<(String, Value)>),
}

/// What the scanner needs from one SKILL.md.
#[derive(Debug, Clone, PartialEq)]
pub struct SkillFrontmatter {
    /// The `name` value when it is a string, else None. The scanner
    /// requires a non-empty (after trim) value.
    pub name: Option<String>,
    /// The `description` value when it is a string, else None.
    pub description: Option<String>,
    /// True only when `disable-model-invocation` parsed as boolean true.
    pub disable_model_invocation: bool,
    /// Everything after the closing `---` line (or the whole text when
    /// there is no frontmatter block).
    pub body: String,
}

/// Parses one document's frontmatter and body. `None` means the Python
/// parser would raise `FrontmatterError` for this text.
#[must_use]
pub fn parse_skill(text: &str) -> Option<SkillFrontmatter> {
    let (fields, body) = parse_document(text)?;
    let get = |key: &str| fields.iter().find(|(k, _)| k == key).map(|(_, v)| v);
    let string_field = |key: &str| match get(key) {
        Some(Value::Str(s)) => Some(s.clone()),
        _ => None,
    };
    Some(SkillFrontmatter {
        name: string_field("name"),
        description: string_field("description"),
        disable_model_invocation: matches!(
            get("disable-model-invocation"),
            Some(Value::Bool(true))
        ),
        body,
    })
}

/// Splits frontmatter from body exactly like `parse_frontmatter`:
/// `(fields, body)`, or `None` on any error the Python parser raises.
#[must_use]
pub fn parse_document(text: &str) -> Option<(Vec<(String, Value)>, String)> {
    let text = text.strip_prefix('\u{feff}').unwrap_or(text);
    let normalized = normalize_crlf(text);
    if normalized.chars().count() > MAX_DOCUMENT_CHARS {
        return None;
    }
    let lines: Vec<&str> = normalized.split('\n').collect();
    if lines.is_empty() || !is_doc_marker(lines[0]) {
        return Some((Vec::new(), normalized));
    }
    let end = find_closing_marker(&lines)?;
    let yaml_lines: Vec<String> = lines[1..end].iter().map(|s| (*s).to_owned()).collect();
    let yaml_chars: usize = yaml_lines.iter().map(|l| l.chars().count() + 1).sum();
    if yaml_chars > MAX_DOCUMENT_CHARS {
        return None;
    }
    let body = lines[end + 1..].join("\n");
    let mut parser = Parser {
        lines: yaml_lines,
        keys_seen: 0,
        collection_items: 0,
    };
    let fields = parser.parse_root()?;
    Some((fields, body))
}

fn normalize_crlf(text: &str) -> String {
    // Only an all-CRLF document is normalized; a lone or mixed CR is content.
    let mut lines: Vec<&str> = text.split('\n').collect();
    if lines.last().is_some_and(|l| l.is_empty()) {
        lines.pop();
    }
    if !lines.is_empty() && lines.iter().all(|l| l.ends_with('\r')) {
        text.replace("\r\n", "\n")
    } else {
        text.to_owned()
    }
}

fn is_doc_marker(line: &str) -> bool {
    let trimmed = line.trim();
    if trimmed == "---" {
        return true;
    }
    let Some(rest) = trimmed.strip_prefix("---") else {
        return false;
    };
    // `---` then whitespace then a `#` comment to end of line.
    let mut chars = rest.chars();
    match chars.next() {
        Some(c) if c.is_whitespace() => rest.trim_start().starts_with('#'),
        _ => false,
    }
}

fn indent_of(line: &str) -> usize {
    line.bytes().take_while(|b| *b == b' ').count()
}

/// Matches the Python block-scalar-key pattern:
/// `^[^#]*:[ \t]+[|>][0-9+-]*[ \t]*(?:#.*)?$` on the right-trimmed line.
fn is_block_scalar_key(line: &str) -> bool {
    let s = line.trim_end();
    let bytes = s.as_bytes();
    for (i, &b) in bytes.iter().enumerate() {
        if b == b'#' {
            return false;
        }
        if b != b':' {
            continue;
        }
        let mut j = i + 1;
        let ws_start = j;
        while j < bytes.len() && matches!(bytes[j], b' ' | b'\t') {
            j += 1;
        }
        if j == ws_start || j >= bytes.len() || !matches!(bytes[j], b'|' | b'>') {
            continue;
        }
        j += 1;
        while j < bytes.len() && (bytes[j].is_ascii_digit() || matches!(bytes[j], b'+' | b'-')) {
            j += 1;
        }
        while j < bytes.len() && matches!(bytes[j], b' ' | b'\t') {
            j += 1;
        }
        if j == bytes.len() || bytes[j] == b'#' {
            return true;
        }
    }
    false
}

fn block_scalar_content_indent(header: &str, parent_indent: usize) -> i64 {
    // Like the Python helper: take the text after the first ':' of the
    // trimmed header line, left-trim it (its first character is the scalar
    // style `|` or `>`), then look at what follows the style character.
    let Some(after_first_colon) = header.split_once(':').map(|(_, rest)| rest) else {
        return -1;
    };
    let after = after_first_colon.trim_start();
    let mut chars = after.chars();
    chars.next(); // the style character
    let info: String = chars.collect::<String>().trim().to_owned();
    match info.chars().next() {
        Some(digit @ '1'..='9') => {
            let d = i64::from(digit as u8 - b'0');
            let parent = i64::try_from(parent_indent).unwrap_or(i64::MAX);
            parent + d
        }
        _ => -1,
    }
}

fn find_closing_marker(lines: &[&str]) -> Option<usize> {
    let n = lines.len();
    let mut i = 1usize;
    while i < n {
        let raw = lines[i];
        let indent = indent_of(raw);
        if is_doc_marker(raw) {
            if indent == 0 {
                return Some(i);
            }
            i += 1;
            continue;
        }
        if is_block_scalar_key(raw) {
            let mut content_indent = block_scalar_content_indent(raw.trim(), indent);
            i += 1;
            while i < n {
                let body = lines[i];
                if body.trim().is_empty() {
                    i += 1;
                    continue;
                }
                let body_indent = indent_of(body);
                if body_indent <= indent {
                    break;
                }
                if content_indent < 0 {
                    content_indent = i64::try_from(body_indent).unwrap_or(i64::MAX);
                }
                #[allow(clippy::cast_possible_truncation)]
                #[allow(clippy::cast_sign_loss)]
                let ci = content_indent as usize;
                if body_indent < ci {
                    break;
                }
                i += 1;
            }
            continue;
        }
        i += 1;
    }
    None
}

struct Parser {
    lines: Vec<String>,
    keys_seen: usize,
    collection_items: usize,
}

impl Parser {
    fn check_depth(depth: usize) -> Option<()> {
        if depth > MAX_NESTING_DEPTH {
            return None;
        }
        Some(())
    }

    fn check_key(&mut self) -> Option<()> {
        self.keys_seen += 1;
        if self.keys_seen > MAX_KEYS {
            return None;
        }
        Some(())
    }

    fn check_item(&mut self) -> Option<()> {
        self.collection_items += 1;
        if self.collection_items > MAX_COLLECTION_ITEMS {
            return None;
        }
        Some(())
    }

    fn check_scalar(value: String) -> Option<String> {
        if value.chars().count() > MAX_SCALAR_LENGTH {
            return None;
        }
        Some(value)
    }

    fn is_blank(line: &str) -> bool {
        line.trim().is_empty()
    }

    fn is_comment(line: &str) -> bool {
        line.trim_start().starts_with('#')
    }

    fn is_list_marker(stripped: &str) -> bool {
        stripped == "-" || stripped.starts_with("- ")
    }

    fn skip_noise(&self, mut idx: usize) -> usize {
        while idx < self.lines.len() {
            let line = &self.lines[idx];
            if Self::is_blank(line) || Self::is_comment(line) {
                idx += 1;
            } else {
                break;
            }
        }
        idx
    }

    fn parse_root(&mut self) -> Option<Vec<(String, Value)>> {
        let idx = self.skip_noise(0);
        if idx >= self.lines.len() {
            return Some(Vec::new());
        }
        if Self::is_list_marker(self.lines[idx].trim()) {
            return None;
        }
        let (data, _) = self.parse_mapping(idx, 0, 0)?;
        Some(data)
    }

    fn parse_mapping(
        &mut self,
        mut idx: usize,
        indent: usize,
        depth: usize,
    ) -> Option<(Vec<(String, Value)>, usize)> {
        Self::check_depth(depth)?;
        let mut data: Vec<(String, Value)> = Vec::new();
        loop {
            idx = self.skip_noise(idx);
            if idx >= self.lines.len() {
                break;
            }
            let line = self.lines[idx].clone();
            let ind = indent_of(&line);
            if ind < indent {
                break;
            }
            if ind > indent {
                return None;
            }
            let stripped = line.trim().to_owned();
            if Self::is_list_marker(&stripped) {
                return None;
            }
            let (key, rest) = split_key(&stripped)?;
            idx += 1;
            self.check_key()?;
            let (value, next) = self.parse_value(idx, indent, &rest, depth)?;
            idx = next;
            store_mapping_value(&mut data, key, value)?;
        }
        Some((data, idx))
    }

    fn parse_inline_mapping(
        &mut self,
        mut idx: usize,
        indent: usize,
        first_rest: &str,
        depth: usize,
    ) -> Option<(Vec<(String, Value)>, usize)> {
        let mut data: Vec<(String, Value)> = Vec::new();
        let (key, rest) = split_key(first_rest)?;
        Self::check_depth(depth)?;
        self.check_key()?;
        let (value, next) = self.parse_value(idx, indent, &rest, depth)?;
        idx = next;
        store_mapping_value(&mut data, key, value)?;
        loop {
            idx = self.skip_noise(idx);
            if idx >= self.lines.len() {
                break;
            }
            let line = self.lines[idx].clone();
            let ind = indent_of(&line);
            if ind < indent {
                break;
            }
            if ind > indent {
                return None;
            }
            let stripped = line.trim().to_owned();
            if Self::is_list_marker(&stripped) {
                return None;
            }
            let (key, rest) = split_key(&stripped)?;
            idx += 1;
            self.check_key()?;
            let (value, next) = self.parse_value(idx, indent, &rest, depth)?;
            idx = next;
            store_mapping_value(&mut data, key, value)?;
        }
        Some((data, idx))
    }

    fn parse_block_list(
        &mut self,
        mut idx: usize,
        indent: usize,
        depth: usize,
    ) -> Option<(Vec<Value>, usize)> {
        Self::check_depth(depth)?;
        let mut items = Vec::new();
        loop {
            idx = self.skip_noise(idx);
            if idx >= self.lines.len() {
                break;
            }
            let line = self.lines[idx].clone();
            let ind = indent_of(&line);
            if ind < indent {
                break;
            }
            if ind > indent {
                return None;
            }
            let stripped = line.trim().to_owned();
            if !Self::is_list_marker(&stripped) {
                break;
            }
            let rest = stripped[1..].trim_start().to_owned();
            idx += 1;
            self.check_item()?;
            let (item, next) = self.parse_list_item(idx, indent, &rest, depth)?;
            idx = next;
            items.push(item);
        }
        Some((items, idx))
    }

    fn parse_list_item(
        &mut self,
        idx: usize,
        indent: usize,
        rest: &str,
        depth: usize,
    ) -> Option<(Value, usize)> {
        if rest.is_empty() {
            return self.parse_bare_list_item(idx, indent, depth);
        }
        if rest.starts_with('|') || rest.starts_with('>') {
            let header = strip_inline_comment(rest);
            return self.parse_block_scalar(idx, indent, &header);
        }
        if looks_like_key(rest) {
            let (map, next) = self.parse_inline_mapping(idx, indent + 2, rest, depth + 1)?;
            return Some((Value::Map(map), next));
        }
        // Plain scalar list item, possibly continued on following lines.
        let visible_raw = strip_inline_comment(rest);
        let visible = visible_raw.trim().to_owned();
        if visible.is_empty() {
            return self.parse_bare_list_item(idx, indent, depth);
        }
        let first = visible.chars().next().expect("non-empty checked");
        if matches!(first, '"' | '\'' | '[' | '{')
            || visible_raw != rest
            || !plain_start_ok(&visible)
        {
            return Some((self.parse_inline(rest)?, idx));
        }
        let (folded, next) = self.collect_plain(idx, indent, vec![visible]);
        Some((coerce(&folded)?, next))
    }

    fn parse_bare_list_item(
        &mut self,
        idx: usize,
        indent: usize,
        depth: usize,
    ) -> Option<(Value, usize)> {
        let nested = self.skip_noise(idx);
        if nested >= self.lines.len() {
            return Some((Value::Null, nested));
        }
        if indent_of(&self.lines[nested]) <= indent {
            return Some((Value::Null, nested));
        }
        self.parse_nested_or_plain(nested, indent, depth)
    }

    fn parse_nested_or_plain(
        &mut self,
        idx: usize,
        parent_indent: usize,
        depth: usize,
    ) -> Option<(Value, usize)> {
        let line = self.lines[idx].clone();
        let stripped = line.trim();
        if plain_start_ok(stripped) && !content_starts_with_tab(&line) {
            return self.parse_plain_node(idx, parent_indent);
        }
        self.parse_nested(idx, parent_indent, depth + 1)
    }

    fn parse_plain_node(&mut self, idx: usize, parent_indent: usize) -> Option<(Value, usize)> {
        let line = self.lines[idx].clone();
        let visible_raw = strip_inline_comment(&line);
        let content = visible_raw.trim().to_owned();
        if visible_raw != line {
            return Some((coerce(&content)?, idx + 1));
        }
        let (folded, next) = self.collect_plain(idx + 1, parent_indent, vec![content]);
        Some((coerce(&folded)?, next))
    }

    /// Collects plain-scalar continuation lines starting at `idx`,
    /// mirroring the Python parser's plain folding exactly: blank lines
    /// become line breaks, single breaks fold to a space, a comment or
    /// tab-indented or colon-break line ends the scalar without being
    /// consumed, and a line carrying an inline comment ends it after
    /// that line.
    fn collect_plain(
        &mut self,
        mut idx: usize,
        parent_indent: usize,
        mut parts: Vec<String>,
    ) -> (String, usize) {
        let mut pending_blanks = 0usize;
        while idx < self.lines.len() {
            let line = self.lines[idx].clone();
            if Self::is_blank(&line) {
                if line.contains('\t') {
                    break;
                }
                pending_blanks += 1;
                idx += 1;
                continue;
            }
            let ind = indent_of(&line);
            if ind <= parent_indent {
                break;
            }
            if content_starts_with_tab(&line) {
                break;
            }
            let visible_raw = strip_inline_comment(&line);
            let content = visible_raw.trim().to_owned();
            if content.is_empty() || colon_break(&content) {
                break;
            }
            for _ in 0..pending_blanks {
                parts.push(String::new());
            }
            pending_blanks = 0;
            let had_comment = visible_raw != line;
            parts.push(content);
            idx += 1;
            if had_comment {
                break;
            }
        }
        (fold_parts(&parts), idx)
    }

    fn parse_value(
        &mut self,
        idx: usize,
        parent_indent: usize,
        rest: &str,
        depth: usize,
    ) -> Option<(Value, usize)> {
        if rest.is_empty() || strip_inline_comment(rest).trim().is_empty() {
            let nested = self.skip_noise(idx);
            if nested < self.lines.len() && indent_of(&self.lines[nested]) > parent_indent {
                return self.parse_nested_or_plain(nested, parent_indent, depth);
            }
            return Some((Value::Null, idx));
        }
        if rest.starts_with('|') || rest.starts_with('>') {
            let header = strip_inline_comment(rest);
            return self.parse_block_scalar(idx, parent_indent, &header);
        }
        // Inline plain scalar, possibly continued on following lines.
        // Quoted/flow values and values whose first line carries a
        // comment keep the single-line inline path, as in the Python
        // parser these rules mirror.
        let visible_raw = strip_inline_comment(rest);
        let visible = visible_raw.trim().to_owned();
        if visible.is_empty() {
            return Some((Value::Null, idx));
        }
        let first = visible.chars().next().expect("non-empty checked");
        if matches!(first, '"' | '\'' | '[' | '{')
            || visible_raw != rest
            || !plain_start_ok(&visible)
        {
            return Some((self.parse_inline(rest)?, idx));
        }
        let (folded, next) = self.collect_plain(idx, parent_indent, vec![visible]);
        Some((coerce(&folded)?, next))
    }

    fn parse_nested(
        &mut self,
        idx: usize,
        parent_indent: usize,
        depth: usize,
    ) -> Option<(Value, usize)> {
        Self::check_depth(depth)?;
        let line = &self.lines[idx];
        let ind = indent_of(line);
        if ind <= parent_indent {
            return Some((Value::Null, idx));
        }
        if Self::is_list_marker(line.trim()) {
            let (items, next) = self.parse_block_list(idx, ind, depth)?;
            return Some((Value::List(items), next));
        }
        let (map, next) = self.parse_mapping(idx, ind, depth)?;
        Some((Value::Map(map), next))
    }

    fn parse_block_scalar(
        &mut self,
        mut idx: usize,
        parent_indent: usize,
        header: &str,
    ) -> Option<(Value, usize)> {
        let style = header.chars().next()?;
        let mut info = header[1..].trim().to_owned();
        let mut chomp = Chomp::Clip;
        let mut explicit_indent: Option<usize> = None;
        if !info.is_empty() {
            let first = info.chars().next().expect("non-empty checked");
            if ('1'..='9').contains(&first) {
                explicit_indent = Some(first as usize - '0' as usize);
                info = info[first.len_utf8()..].to_owned();
            }
            match info.chars().next() {
                Some('-') => chomp = Chomp::Strip,
                Some('+') => chomp = Chomp::Keep,
                _ => {}
            }
        }

        let mut raw: Vec<String> = Vec::new();
        while idx < self.lines.len() {
            let line = self.lines[idx].clone();
            if Self::is_blank(&line) {
                // A whitespace-only line is content, not a blank line.
                raw.push(line);
                idx += 1;
                continue;
            }
            if indent_of(&line) <= parent_indent {
                break;
            }
            raw.push(line);
            idx += 1;
        }

        let content_indent = if let Some(n) = explicit_indent {
            parent_indent + n
        } else {
            raw.iter()
                .filter(|l| !l.trim().is_empty())
                .map(|l| indent_of(l))
                .min()
                .unwrap_or(parent_indent + 1)
        };

        let parts: Vec<String> = raw
            .iter()
            .map(|line| {
                if line.is_empty() {
                    String::new()
                } else if line.chars().count() >= content_indent {
                    line.chars().skip(content_indent).collect()
                } else {
                    // The Python parser compares lengths in characters and
                    // in bytes for the slice; short lines become empty.
                    String::new()
                }
            })
            .collect();

        let mut result = if style == '|' {
            parts.join("\n")
        } else {
            fold_parts(&parts)
        };
        match chomp {
            Chomp::Strip => {
                while result.ends_with('\n') {
                    result.pop();
                }
            }
            Chomp::Clip => {
                let stripped = result.trim_end_matches('\n');
                result = if stripped.is_empty() {
                    String::new()
                } else {
                    format!("{stripped}\n")
                };
            }
            Chomp::Keep => {
                if !raw.is_empty() {
                    result.push('\n');
                }
            }
        }
        Some((Value::Str(Self::check_scalar(result)?), idx))
    }

    fn parse_inline(&mut self, s: &str) -> Option<Value> {
        let s = strip_inline_comment(s);
        let s = s.trim().to_owned();
        if s.is_empty() {
            return Some(Value::Null);
        }
        let first = s.chars().next().expect("non-empty checked");
        match first {
            '\'' => Some(Value::Str(parse_single_quoted(&s)?)),
            '"' => Some(Value::Str(parse_double_quoted(&s)?)),
            '[' => {
                check_flow_depth(&s)?;
                self.parse_flow_list(&s)
            }
            '{' => {
                check_flow_depth(&s)?;
                self.parse_flow_map(&s)
            }
            _ => coerce(&s),
        }
    }

    fn parse_flow_list(&mut self, s: &str) -> Option<Value> {
        let chars: Vec<char> = s.chars().collect();
        let end = find_flow_end(&chars, 1)?;
        let trailing: String = chars[end + 1..].iter().collect();
        if !trailing.trim().is_empty() {
            return None;
        }
        let inner: String = chars[1..end].iter().collect();
        let mut out = Vec::new();
        for part in split_flow(&inner)? {
            let p = part.trim();
            if !p.is_empty() {
                self.check_item()?;
                out.push(self.parse_inline(p)?);
            }
        }
        Some(Value::List(out))
    }

    fn parse_flow_map(&mut self, s: &str) -> Option<Value> {
        let chars: Vec<char> = s.chars().collect();
        let end = find_flow_end(&chars, 1)?;
        let trailing: String = chars[end + 1..].iter().collect();
        if !trailing.trim().is_empty() {
            return None;
        }
        let inner: String = chars[1..end].iter().collect();
        let mut data: Vec<(String, Value)> = Vec::new();
        for part in split_flow(&inner)? {
            let p = part.trim();
            if p.is_empty() {
                continue;
            }
            let (key, rest) = split_key(p)?;
            self.check_key()?;
            if data.iter().any(|(k, _)| *k == key) {
                return None;
            }
            let value = if rest.is_empty() {
                Value::Null
            } else {
                self.parse_inline(&rest)?
            };
            data.push((key, value));
        }
        Some(Value::Map(data))
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Chomp {
    Clip,
    Strip,
    Keep,
}

fn store_mapping_value(data: &mut Vec<(String, Value)>, key: String, value: Value) -> Option<()> {
    if data.iter().any(|(k, _)| *k == key) {
        return None;
    }
    data.push((key, value));
    Some(())
}

fn colon_break(content: &str) -> bool {
    let chars: Vec<char> = content.chars().collect();
    chars
        .iter()
        .enumerate()
        .any(|(i, c)| *c == ':' && matches!(chars.get(i + 1), None | Some(' ' | '\t')))
}

fn plain_start_ok(content: &str) -> bool {
    if content.is_empty() || colon_break(content) {
        return false;
    }
    let mut chars = content.chars();
    let first = chars.next().expect("non-empty checked");
    if ",[]{}#&*!|>'\"%@`".contains(first) {
        return false;
    }
    if matches!(first, '?' | ':' | '-') {
        return matches!(chars.next(), Some(second) if !matches!(second, ' ' | '\t'));
    }
    true
}

fn content_starts_with_tab(line: &str) -> bool {
    line.chars().nth(indent_of(line)) == Some('\t')
}

fn fold_separator(previous: &str, current: &str) -> &'static str {
    let indented = |s: &str| s.starts_with(' ') || s.starts_with('\t');
    if indented(previous) || indented(current) {
        "\n"
    } else {
        " "
    }
}

fn fold_parts(parts: &[String]) -> String {
    let mut result = String::new();
    for (index, part) in parts.iter().enumerate() {
        if part.is_empty() {
            result.push('\n');
            continue;
        }
        if index > 0 && !parts[index - 1].is_empty() {
            result.push_str(fold_separator(&parts[index - 1], part));
        }
        result.push_str(part);
    }
    result
}

fn check_flow_depth(s: &str) -> Option<()> {
    let mut depth: i64 = 0;
    let mut maximum: i64 = 0;
    for c in s.chars() {
        if c == '[' || c == '{' {
            depth += 1;
            maximum = maximum.max(depth);
        } else if c == ']' || c == '}' {
            depth -= 1;
        }
    }
    if maximum > 64 {
        return None;
    }
    Some(())
}

fn coerce(s: &str) -> Option<Value> {
    let low = s.to_lowercase();
    match low.as_str() {
        "true" | "yes" | "on" => Some(Value::Bool(true)),
        "false" | "no" | "off" => Some(Value::Bool(false)),
        "null" | "~" => Some(Value::Null),
        _ => Some(Value::Str(Parser::check_scalar(s.to_owned())?)),
    }
}

fn find_flow_end(chars: &[char], start: usize) -> Option<usize> {
    let mut depth: i64 = 1;
    let mut quote: Option<char> = None;
    let mut i = start;
    while i < chars.len() {
        let c = chars[i];
        if let Some(q) = quote {
            if q == '\'' {
                if c == '\'' {
                    if chars.get(i + 1) == Some(&'\'') {
                        i += 2;
                        continue;
                    }
                    quote = None;
                }
            } else if c == '\\' {
                i += 2;
                continue;
            } else if c == '"' {
                quote = None;
            }
        } else if c == '\'' || c == '"' {
            quote = Some(c);
        } else if c == '[' || c == '{' {
            depth += 1;
        } else if c == ']' || c == '}' {
            depth -= 1;
            if depth == 0 {
                return Some(i);
            }
        }
        i += 1;
    }
    None
}

fn split_flow(inner: &str) -> Option<Vec<String>> {
    let chars: Vec<char> = inner.chars().collect();
    let mut parts: Vec<String> = Vec::new();
    let mut quote: Option<char> = None;
    let mut depth: i64 = 0;
    let mut current: Vec<char> = Vec::new();
    let mut i = 0usize;
    while i < chars.len() {
        let c = chars[i];
        if let Some(q) = quote {
            current.push(c);
            if q == '\'' {
                if c == '\'' {
                    if chars.get(i + 1) == Some(&'\'') {
                        current.push('\'');
                        i += 2;
                        continue;
                    }
                    quote = None;
                }
            } else if c == '\\' {
                if let Some(&next) = chars.get(i + 1) {
                    current.push(next);
                    i += 2;
                    continue;
                }
            } else if c == '"' {
                quote = None;
            }
        } else if c == '\'' || c == '"' {
            quote = Some(c);
            current.push(c);
        } else if c == '[' || c == '{' {
            depth += 1;
            current.push(c);
        } else if c == ']' || c == '}' {
            depth -= 1;
            current.push(c);
        } else if c == ',' && depth == 0 {
            parts.push(current.iter().collect());
            current.clear();
        } else {
            current.push(c);
        }
        i += 1;
    }
    if quote.is_some() {
        return None;
    }
    parts.push(current.iter().collect());
    Some(parts)
}

fn parse_single_quoted(s: &str) -> Option<String> {
    let chars: Vec<char> = s.chars().collect();
    let mut result: Vec<char> = Vec::new();
    let mut i = 1usize;
    while i < chars.len() {
        let c = chars[i];
        if c == '\'' {
            if chars.get(i + 1) == Some(&'\'') {
                result.push('\'');
                i += 2;
                continue;
            }
            let trailing: String = chars[i + 1..].iter().collect();
            if !trailing.trim().is_empty() {
                return None;
            }
            return Parser::check_scalar(result.iter().collect());
        }
        result.push(c);
        i += 1;
    }
    None
}

fn double_quote_escape(c: char) -> Option<char> {
    Some(match c {
        'n' => '\n',
        't' => '\t',
        'r' => '\r',
        '0' => '\0',
        'a' => '\u{7}',
        'b' => '\u{8}',
        'f' => '\u{c}',
        'v' => '\u{b}',
        'e' => '\u{1b}',
        '"' => '"',
        '\\' => '\\',
        '/' => '/',
        ' ' => ' ',
        'N' => '\u{85}',
        '_' => '\u{a0}',
        'L' => '\u{2028}',
        'P' => '\u{2029}',
        _ => return None,
    })
}

fn parse_double_quoted(s: &str) -> Option<String> {
    let chars: Vec<char> = s.chars().collect();
    let mut result: Vec<char> = Vec::new();
    let mut i = 1usize;
    while i < chars.len() {
        let c = chars[i];
        if c == '\\' {
            let e = *chars.get(i + 1)?;
            if matches!(e, 'x' | 'u' | 'U') && i + 2 < chars.len() {
                let width = match e {
                    'x' => 2,
                    'u' => 4,
                    _ => 8,
                };
                let digits: Vec<char> = chars
                    .get(i + 2..i + 2 + width)
                    .map_or_else(Vec::new, <[char]>::to_vec);
                if digits.len() == width && digits.iter().all(char::is_ascii_hexdigit) {
                    let text: String = digits.iter().collect();
                    let code = u32::from_str_radix(&text, 16).ok()?;
                    result.push(char::from_u32(code)?);
                    i += 2 + width;
                    continue;
                }
            }
            result.push(double_quote_escape(e).unwrap_or(e));
            i += 2;
        } else if c == '"' {
            let trailing: String = chars[i + 1..].iter().collect();
            if !trailing.trim().is_empty() {
                return None;
            }
            return Parser::check_scalar(result.iter().collect());
        } else {
            result.push(c);
            i += 1;
        }
    }
    None
}

/// Splits `key: rest` at the first top-level colon followed by whitespace
/// or end of line, respecting quoted keys like the Python parser.
fn split_key(s: &str) -> Option<(String, String)> {
    let chars: Vec<char> = s.chars().collect();
    let mut quote: Option<char> = None;
    let mut i = 0usize;
    while i < chars.len() {
        let c = chars[i];
        if let Some(q) = quote {
            if q == '\'' {
                if c == '\'' {
                    if chars.get(i + 1) == Some(&'\'') {
                        i += 2;
                        continue;
                    }
                    quote = None;
                }
            } else if c == '\\' {
                i += 2;
                continue;
            } else if c == '"' {
                quote = None;
            }
        } else if c == '\'' || c == '"' {
            quote = Some(c);
        } else if c == ':' {
            let next = chars.get(i + 1);
            if next.is_none() || matches!(next, Some(' ' | '\t')) {
                let key_text: String = chars[..i].iter().collect();
                let rest: String = chars[i + 1..]
                    .iter()
                    .collect::<String>()
                    .trim_start()
                    .to_owned();
                return Some((clean_key(&key_text), rest));
            }
        }
        i += 1;
    }
    None
}

fn looks_like_key(s: &str) -> bool {
    split_key(s).is_some()
}

fn clean_key(key: &str) -> String {
    let key = key.trim();
    let chars: Vec<char> = key.chars().collect();
    if chars.len() >= 2 {
        let first = chars[0];
        let last = chars[chars.len() - 1];
        if first == last && (first == '\'' || first == '"') {
            let parsed = if first == '\'' {
                parse_single_quoted(key)
            } else {
                parse_double_quoted(key)
            };
            if let Some(parsed) = parsed {
                return parsed;
            }
            return chars[1..chars.len() - 1].iter().collect();
        }
    }
    key.to_owned()
}

fn strip_inline_comment(s: &str) -> String {
    let chars: Vec<char> = s.chars().collect();
    let mut out: Vec<char> = Vec::with_capacity(chars.len());
    let mut quote: Option<char> = None;
    let mut i = 0usize;
    while i < chars.len() {
        let c = chars[i];
        if let Some(q) = quote {
            out.push(c);
            if q == '\'' {
                if c == '\'' {
                    if chars.get(i + 1) == Some(&'\'') {
                        out.push('\'');
                        i += 1;
                    } else {
                        quote = None;
                    }
                }
            } else if c == '\\' {
                if let Some(&next) = chars.get(i + 1) {
                    out.push(next);
                    i += 1;
                }
            } else if c == '"' {
                quote = None;
            }
        } else if c == '\'' || c == '"' {
            quote = Some(c);
            out.push(c);
        } else if c == '#' && (i == 0 || matches!(chars.get(i - 1), Some(' ' | '\t'))) {
            break;
        } else {
            out.push(c);
        }
        i += 1;
    }
    out.iter().collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn skill(text: &str) -> SkillFrontmatter {
        parse_skill(text).expect("parse")
    }

    #[test]
    fn plain_fields_and_body() {
        let f = skill("---\nname: pdf-tools\ndescription: Make PDFs\n---\nBody here.\n");
        assert_eq!(f.name.as_deref(), Some("pdf-tools"));
        assert_eq!(f.description.as_deref(), Some("Make PDFs"));
        assert!(!f.disable_model_invocation);
        assert_eq!(f.body, "Body here.\n");
    }

    #[test]
    fn no_frontmatter_is_empty_fields() {
        let f = skill("Just a body.\n");
        assert_eq!(f.name, None);
        assert_eq!(f.body, "Just a body.\n");
    }

    #[test]
    fn quoted_scalars_and_comments() {
        let f = skill(
            "---\nname: 'it''s-a-skill' # trailing comment\ndescription: \"with \\\"escapes\\\" and \\n newline\"\n---\nB\n",
        );
        assert_eq!(f.name.as_deref(), Some("it's-a-skill"));
        assert_eq!(
            f.description.as_deref(),
            Some("with \"escapes\" and \n newline")
        );
        let f = skill("---\nname: \"bad\\x41name\"\ndescription: d\n---\nB\n");
        assert_eq!(f.name.as_deref(), Some("badAname"));
    }

    #[test]
    fn literal_and_folded_blocks() {
        let f = skill("---\nname: x\ndescription: |\n  line one\n  line two\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("line one\nline two\n"));
        let f = skill(
            "---\nname: x\ndescription: >\n  folded one\n  folded two\n\n  new para\n---\nB\n",
        );
        assert_eq!(
            f.description.as_deref(),
            Some("folded one folded two\nnew para\n")
        );
        let f = skill("---\nname: x\ndescription: |-\n  stripped\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("stripped"));
        let f = skill("---\nname: x\ndescription: |+\n  kept\n\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("kept\n\n"));
    }

    #[test]
    fn block_scalar_may_contain_marker_line() {
        let f = skill("---\nname: x\ndescription: |\n  ---\n  still desc\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("---\nstill desc\n"));
        assert_eq!(f.body, "B\n");
    }

    #[test]
    fn disable_flag_coercions() {
        for (raw, expected) in [
            ("true", true),
            ("True", true),
            ("yes", true),
            ("on", true),
            ("false", false),
            ("no", false),
            ("\"true\"", false),
            ("'true'", false),
            ("1", false),
        ] {
            let text =
                format!("---\nname: x\ndescription: d\ndisable-model-invocation: {raw}\n---\nB\n");
            assert_eq!(skill(&text).disable_model_invocation, expected, "raw={raw}");
        }
    }

    #[test]
    fn nested_and_flow_values_parse() {
        let text = "---\nname: x\ndescription: d\nmetadata:\n  category: tools\n  tags: [a, 'b, c', \"d\"]\nempty:\n---\nB\n";
        let f = skill(text);
        assert_eq!(f.name.as_deref(), Some("x"));
        let text = "---\nname: x\ndescription: d\nlist:\n  - one\n  - two\n---\nB\n";
        assert_eq!(skill(text).name.as_deref(), Some("x"));
    }

    #[test]
    fn rejections_match_python() {
        // Unclosed block.
        assert!(parse_skill("---\nname: x\n").is_none());
        // Duplicate key.
        assert!(parse_skill("---\nname: x\nname: y\ndescription: d\n---\nB\n").is_none());
        // Duplicate key in flow map.
        assert!(parse_skill("---\nname: x\ndescription: d\nm: {a: 1, a: 2}\n---\nB\n").is_none());
        // Unterminated quotes.
        assert!(parse_skill("---\nname: 'x\ndescription: d\n---\nB\n").is_none());
        assert!(parse_skill("---\nname: \"x\ndescription: d\n---\nB\n").is_none());
        // Trailing content after a quoted string.
        assert!(parse_skill("---\nname: 'x' junk\ndescription: d\n---\nB\n").is_none());
        // Bad indentation.
        assert!(parse_skill("---\nname: x\n  description: d\n---\nB\n").is_none());
        // Root sequence.
        assert!(parse_skill("---\n- item\n---\nB\n").is_none());
        // Malformed mapping line.
        assert!(parse_skill("---\njust text\n---\nB\n").is_none());
        // Surrogate escape.
        assert!(parse_skill("---\nname: \"\\ud800x\"\ndescription: d\n---\nB\n").is_none());
        // Oversized scalar.
        let big = "y".repeat(MAX_SCALAR_LENGTH + 1);
        assert!(parse_skill(&format!("---\nname: {big}\ndescription: d\n---\nB\n")).is_none());
    }

    #[test]
    fn plain_multiline_scalars() {
        // Value entirely on following indented lines.
        let f = skill(
            "---\nname: x\ndescription:\n  First line\n  second line\nlicense: MIT\n---\nB\n",
        );
        assert_eq!(f.description.as_deref(), Some("First line second line"));
        // Continuation of a value started on the key line.
        let f = skill("---\nname: x\ndescription: First\n  second line\nlicense: MIT\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("First second line"));
        // A blank line inside the scalar becomes a line break.
        let f = skill("---\nname: x\ndescription:\n  First para\n\n  second para\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("First para\nsecond para"));
        // More-indented continuation lines fold to a space (plain style,
        // unlike block scalars), matching the Python parser's fix.
        let f = skill("---\nname: x\ndescription: First\n  second\n    indented third\n---\nB\n");
        assert_eq!(
            f.description.as_deref(),
            Some("First second indented third")
        );
        // Plain scalars in list items continue the same way, and a bare
        // dash at the end of the block is a null item, not a crash.
        let text = "---\nname: x\ndescription: d\ntags:\n  - first\n    continued\n  -\n---\nB\n";
        let (fields, _) = parse_document(text).expect("list plain");
        let tags = fields.iter().find(|(k, _)| k == "tags").map(|(_, v)| v);
        assert_eq!(
            tags,
            Some(&Value::List(vec![
                Value::Str("first continued".to_owned()),
                Value::Null
            ]))
        );
        // The real-world shape from vercel-react-native-skills.
        let f = skill(
            "---\nname: vercel-react-native-skills\ndescription:\n  React Native and Expo best practices for building performant mobile apps. Use\n  when building React Native components, optimizing list performance,\n  implementing animations, or working with native modules. Triggers on tasks\n  involving React Native, Expo, mobile performance, or native platform APIs.\nlicense: MIT\n---\nB\n",
        );
        assert_eq!(
            f.description.as_deref(),
            Some(
                "React Native and Expo best practices for building performant mobile apps. Use when building React Native components, optimizing list performance, implementing animations, or working with native modules. Triggers on tasks involving React Native, Expo, mobile performance, or native platform APIs."
            )
        );
        // A nested mapping under an empty value is still a mapping.
        let f = skill("---\nname: x\ndescription: d\nmetadata:\n  category: tools\n---\nB\n");
        assert_eq!(f.name.as_deref(), Some("x"));
        // A following key at the parent indent ends the scalar.
        let f = skill("---\nname: x\ndescription: First\n  second\nlicense: MIT\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("First second"));
    }

    #[test]
    fn crlf_and_bom_documents() {
        let f = skill("\u{feff}---\r\nname: x\r\ndescription: d\r\n---\r\nBody\r\n");
        assert_eq!(f.name.as_deref(), Some("x"));
        assert_eq!(f.body, "Body\n");
    }

    #[test]
    fn numbers_stay_strings() {
        let f = skill("---\nname: x\ndescription: 12345\n---\nB\n");
        assert_eq!(f.description.as_deref(), Some("12345"));
    }

    #[test]
    fn quoted_keys() {
        let f = skill("---\n'name': x\ndescription: d\n---\nB\n");
        assert_eq!(f.name.as_deref(), Some("x"));
    }

    struct Rng(u64);
    impl Rng {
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
        let seed = "---\nname: 'x''y'\ndescription: |\n  folded text\n  more\nmetadata:\n  tags: [a, b]\n  nested:\n    k: \"v\\u00e9\"\n---\nBody 😀 text\n";
        let alphabet: Vec<char> = seed.chars().collect();
        let mut rng = Rng(0xA076_1D64_78BD_642F);
        for _ in 0..100_000 {
            let mut chars = alphabet.clone();
            let edits = 1 + rng.below(8);
            for _ in 0..edits {
                match rng.below(3) {
                    0 if !chars.is_empty() => {
                        let i = rng.below(chars.len());
                        chars[i] = char::from(rng.byte());
                    }
                    1 if !chars.is_empty() => {
                        let i = rng.below(chars.len());
                        chars.remove(i);
                    }
                    _ => {
                        let i = rng.below(chars.len() + 1);
                        chars.insert(i, alphabet[rng.below(alphabet.len())]);
                    }
                }
            }
            let text: String = chars.iter().collect();
            let _ = parse_skill(&text);
        }
    }
}
