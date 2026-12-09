/* Jackfield frontend domain utilities (no build step). */
"use strict";

(function () {
/* Keep transport, formatting, parsing, and safe rendering independent from the
 * Vue application. The app consumes this small browser-global interface so the
 * same policy can be exercised without mounting the full UI. */
/* Identical in-flight reads fan in to one request, the same policy the backend
 * already applies to concurrent identical reads. Only *in-flight* work is
 * shared: a completed response is never cached, so the filesystem stays the
 * source of truth and a later read always re-reads it. */
const IN_FLIGHT_READS = new Map();

/* `fresh: true` is an explicit Retry: it never joins a read issued before the
 * user asked again, and it becomes the read later identical callers join. The
 * replaced read's completion must not evict its replacement from the table. */
async function api(url, { fresh = false, ...opts } = {}) {
  if (opts.method && opts.method !== "GET") return requestJson(url, opts);
  const inFlight = IN_FLIGHT_READS.get(url);
  if (inFlight && !fresh) return inFlight;
  const pending = requestJson(url, opts).finally(() => {
    if (IN_FLIGHT_READS.get(url) === pending) IN_FLIGHT_READS.delete(url);
  });
  IN_FLIGHT_READS.set(url, pending);
  return pending;
}

/* Every state-changing request declares JSON unless it carries a form or a
 * file, which set their own type. The backend rejects a mutating POST without
 * it (R9), and a body-less toggle or purge is still a JSON-shaped request. */
function withJsonType(opts) {
  const method = String(opts.method || "GET").toUpperCase();
  if (method === "GET" || method === "HEAD") return opts;
  const body = opts.body;
  if (typeof FormData !== "undefined" && body instanceof FormData) return opts;
  if (typeof Blob !== "undefined" && body instanceof Blob) return opts;
  const headers = { ...(opts.headers || {}) };
  if (!Object.keys(headers).some((k) => k.toLowerCase() === "content-type")) headers["Content-Type"] = "application/json";
  return { ...opts, headers };
}

const enc = encodeURIComponent;

/* A state-changing call with an optional JSON body. */
function post(url, body) {
  return api(url, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
}

/* Cancels a staged source-update review. */
const discardReview = (id) => api("/api/source-updates/reviews/" + enc(id), { method: "DELETE" });

/* A previewed batch change: `execute` sends exactly the previewed input with
 * that preview's plan id. */
async function batchPlan(input) {
  const plan = await post("/api/batch/preview", input);
  return { input, plan, execute: () => post("/api/batch/execute", { ...input, plan_id: plan.plan_id }) };
}

async function requestJson(url, opts = {}) {
  const res = await fetch(url, withJsonType(opts));
  let data = null;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    try { data = await res.json(); } catch (error) { if (res.ok) throw error; }
  }
  if (!res.ok) throw Object.assign(new Error(data?.error || "HTTP " + res.status), { status: res.status, code: data?.code });
  return data;
}

/* Hand a blob to the browser as a download. */
function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  try {
    a.href = url; a.download = filename; document.body.appendChild(a); a.click();
  } finally {
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
}

/* A failed download may carry a structured JSON code even though the
 * successful response is binary. */
async function apiBlob(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const error = new Error("HTTP " + res.status);
    if ((res.headers.get("content-type") || "").includes("application/json")) {
      try {
        const payload = await res.json();
        if (typeof payload?.code === "string") error.code = payload.code;
      } catch { /* Keep the HTTP error when the response has no readable JSON. */ }
    }
    throw error;
  }
  return { blob: await res.blob(), filename: filenameFromResponse(res) };
}

function archiveDownloadError(error) {
  if (error?.code === "backup_source_changed") {
    return "The library changed while the backup was being prepared. Wait for changes to finish, then try the download again.";
  }
  return "The backup could not be downloaded.";
}

function filenameFromResponse(res) {
  const disposition = (res.headers && res.headers.get && res.headers.get("Content-Disposition")) || "";
  const match = /filename="?([^";]+)"?/.exec(disposition);
  return match ? match[1] : "";
}

const HTML_ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => HTML_ESCAPES[c]);
}

/* Intl formatters are expensive to construct (each one resolves locale data)
 * and cheap to reuse. The Library renders a count per row, so building a new
 * formatter per call constructed ~740 of them on every re-render of a
 * 700-row list -- including re-renders caused by unrelated state such as a
 * toast. A formatter is a pure function of (locale, options), so sharing one
 * changes no output. Bounded so a stream of distinct options cannot grow it. */
const FORMATTER_CACHE_LIMIT = 64;
const numberFormatters = new Map();
const dateFormatters = new Map();

function cachedFormatter(cache, Ctor, locale, options) {
  const key = (locale || "") + "|" + JSON.stringify(options || {});
  let formatter = cache.get(key);
  if (!formatter) {
    formatter = new Ctor(locale || undefined, options);
    if (cache.size >= FORMATTER_CACHE_LIMIT) cache.clear();
    cache.set(key, formatter);
  }
  return formatter;
}

function numberFormatter(locale, options = {}) {
  return cachedFormatter(numberFormatters, Intl.NumberFormat, locale, options);
}

function dateFormatter(locale, options = {}) {
  return cachedFormatter(dateFormatters, Intl.DateTimeFormat, locale, options);
}

/* The "Regional format" preference arrives as "system" or a locale tag. */
function formatNumber(value, locale, options) {
  return numberFormatter(locale === "system" ? undefined : locale, options).format(value);
}

function formatDate(value, locale, options) {
  return dateFormatter(locale === "system" ? undefined : locale, options).format(value);
}

/* One reader for the several shapes the API uses for the same observation:
 * a top-level flag (`malformed`, `decode_error`, `addressable`, `disabled`) and
 * the backend's `instance_states` vocabulary. Every surface that decides what
 * state a record is in must go through here, so a state added to the vocabulary
 * cannot appear in one surface and be missing from another. */
/* The backend's precise reason for an unreadable document. It already carries
 * one; collapsing every reason into the single word "Malformed" throws it away.
 *
 * A symlinked skill directory whose target sits outside its managed root is the
 * common case: the tool deliberately refuses to follow it (SCOPE-2 in
 * loader.py, because `jackfield install` symlinks by default and a followed
 * link would let a write land outside the root). The document is not corrupt —
 * it is unreachable on purpose, and the reader's next step is completely
 * different from "repair the frontmatter". */
const LINK_ESCAPE_RE = /escapes managed root|outside the managed root/i;

function observeRecord(record) {
  const source = record || {};
  const raw = source.instance_states || source.states;
  const states = Array.isArray(raw) ? raw : [];
  const has = (key) => states.some((state) => String(state).toLowerCase() === key);
  const decodeError = String(source.decode_error || "");
  return {
    states,
    /* The backend reports an unreadable document as the `invalid` state; a
     * document that cannot be decoded is the same observation, so both fold
     * into one key here and `invalid` stays available as its own label. */
    invalid: has("invalid"),
    /* A refused symlink is still an unreadable document, so `malformedDocument`
     * stays true and every existing count and predicate keeps working. This is
     * a strictly finer reading of the same observation, not a new one. */
    malformedDocument: !!(source.malformed || source.decode_error) || has("invalid") || has("malformed"),
    linkEscape: LINK_ESCAPE_RE.test(decodeError),
    /* SCOPE-2: a link into another managed scope root is read read-only. It
     * is a readable copy, not a refused one, but nothing may write through it. */
    linkFollowed: source.link_followed === true,
    readOnly: source.read_only === true || source.link_followed === true,
    notAddressable: source.addressable === false || has("unaddressable"),
    isDisabled: !!source.disabled || has("disabled"),
  };
}

/* The single classification every state predicate reads. Order is
 * most-specific-first; `invalid` is reported separately from `malformed`
 * because Quality counts them separately. */
function observedStateFor(record) {
  const observed = observeRecord(record);
  if (observed.invalid) return "invalid";
  if (observed.linkEscape) return "linked";
  if (observed.malformedDocument) return "malformed";
  if (observed.notAddressable) return "unaddressable";
  if (observed.isDisabled) return "disabled";
  return "active";
}

/* Skill documents are untrusted. Render Markdown tokens only, keep HTML as
 * text, and never load resources referenced by document images. */
const markdown = globalThis.markdownit?.({ html: false, linkify: false, typographer: false });
const MAX_MARKDOWN_CHARS = 512 * 1024;

function configureMarkdown(md) {
  const rules = md.renderer.rules;
  rules.link_open = (tokens, i, _options, env) => {
    const href = tokens[i].attrGet("href");
    // CommonMark links cannot nest. A closing token has no destination itself.
    env.link = { href, live: env.liveLinks && /^https?:\/\//i.test(href) };
    return env.link.live ? `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">` : "";
  };
  rules.link_close = (_tokens, _i, _options, env) => {
    const { href, live } = env.link;
    return live ? "</a>" : ` <code>${esc(md.normalizeLinkText(href))}</code>`;
  };
  rules.image = (tokens, i, options, env, renderer) => {
    const alt = renderer.renderInlineAsText(tokens[i].children, options, env);
    return esc(alt || "Image");
  };
  rules.table_open = (_tokens, _i, _options, env) => {
    env.tableLabels = [];
    return '<div class="tablewrap" role="region" aria-label="Markdown table" tabindex="0"><table role="table">\n';
  };
  rules.table_close = () => "</table></div>\n";
  rules.tr_open = (tokens, i, options, env, renderer) => {
    env.tableColumn = 0;
    tokens[i].attrSet("role", "row");
    return renderer.renderToken(tokens, i, options);
  };
  for (const group of ["thead", "tbody"]) rules[group + "_open"] = () => `<${group} role="rowgroup">\n`;
  for (const cell of ["th", "td"]) {
    rules[cell + "_open"] = (tokens, i, options, env, renderer) => {
      const alignment = tokens[i].attrGet("style")?.match(/^text-align:(left|center|right)$/)?.[1];
      const align = alignment ? ` class="md-align-${alignment}"` : "";
      if (cell === "th") {
        const label = renderer.renderInlineAsText(tokens[i + 1].children, options, env);
        // Bound repeated labels. The original column header retains its full text.
        const chars = Array.from(label); // by code point, so a cut never splits a surrogate pair
        env.tableLabels.push(esc(chars.length > 120 ? chars.slice(0, 119).join("") + "…" : label));
        return `<th scope="col" role="columnheader"${align}>`;
      }
      const label = env.tableLabels[env.tableColumn++];
      return `<td role="cell"${align}>${label ? `<div class="md-column-label" aria-hidden="true">${label}</div>` : ""}`;
    };
  }
  rules.skill_checkbox = (tokens, i) => tokens[i].meta ?
    '<input type="checkbox" disabled checked aria-label="Completed"> ' :
    '<input type="checkbox" disabled aria-label="Incomplete"> ';
}

if (markdown) configureMarkdown(markdown);

function decorateMarkdown(tokens, lines, marks) {
  for (const [i, token] of tokens.entries()) {
    if (token.type === "inline" && tokens[i - 1]?.type === "paragraph_open" &&
        tokens[i - 2]?.type === "list_item_open") {
      const marker = token.content.match(/^\[([ xX])\](?:[ \t]+|$)/);
      const first = token.children[0];
      if (marker && first?.type === "text" && first.content.startsWith(marker[0])) {
        const checkbox = new token.constructor("skill_checkbox", "", 0);
        checkbox.meta = marker[1] !== " ";
        first.content = first.content.slice(marker[0].length);
        token.children.unshift(checkbox);
      }
    }
    if (!marks?.size || !token.map || !["inline", "tr_open"].includes(token.type)) continue;
    const [start, end] = token.map;
    if (!lines.slice(start, end).some((line) => marks.has(line.trim()))) continue;
    if (token.type === "tr_open") token.attrJoin("class", "md-marked");
    else {
      token.children.unshift(new token.constructor("mark_open", "mark", 1));
      token.children.push(new token.constructor("mark_close", "mark", -1));
    }
  }
}

function renderMarkdown(md, { liveLinks = true, marks } = {}) {
  const source = String(md ?? "");
  if (!source.trim()) return '<p class="md-note">No documentation body.</p>';
  if (!markdown || source.length > MAX_MARKDOWN_CHARS) {
    const reason = markdown ? "This document is too large for formatted preview." : "Formatted preview is unavailable.";
    return `<p class="md-note">${reason}</p><pre><code>${esc(source)}</code></pre>`;
  }
  const env = { liveLinks };
  const tokens = markdown.parse(source, env);
  decorateMarkdown(tokens, marks?.size ? source.replace(/\r\n?/g, "\n").split("\n") : [], marks);
  return markdown.renderer.render(tokens, markdown.options, env);
}

function formatCompat(v) {
  if (!v) return "";
  if (typeof v === "string") return v;
  if (Array.isArray(v)) return v.join(", ");
  if (typeof v === "object") return Object.entries(v).map(([k, val]) => `${k} ${val}`).join(", ");
  return String(v);
}

function formatTools(v) {
  if (!v) return "";
  if (Array.isArray(v)) return v.join(", ");
  return String(v);
}

function syncRecoveryNotice(results) {
  const saved = results.some((result) => Object.keys(result.replaced_to_trash || {}).length);
  const retained = results.flatMap((result) => Object.values(result.retained_backup || {}));
  return (saved ? " The previous folder is in Recovery. Move the current copy to trash before restoring it." : "") +
    (retained.length === 1 ? " A previous folder needs manual recovery at " + retained[0] + "." : "") +
    (retained.length > 1 ? ` ${retained.length} previous folders need manual recovery. First backup location: ${retained[0]}.` : "");
}

const archiveImportPlaces = Object.freeze({ library: "Your library", trash: "Library trash", templates: "Templates", catalog: "Catalog" });
const archiveImportActions = Object.freeze({ add: "Add", replace: "Replace", skip: "Skip" });

function archiveImportPlanValid(plan) {
  return typeof plan?.plan_id === "string" && !!plan.plan_id.trim() && Array.isArray(plan.entries) &&
    plan.entries.every((entry) => typeof entry?.name === "string" && !!entry.name &&
      typeof entry.place === "string" && Object.hasOwn(archiveImportPlaces, entry.place) &&
      typeof entry.action === "string" && Object.hasOwn(archiveImportActions, entry.action) &&
      (entry.reason === undefined || typeof entry.reason === "string"));
}

function archiveImportHasChanges(plan) {
  return archiveImportPlanValid(plan) && plan.entries.some((entry) => entry.action === "add" || entry.action === "replace");
}

function archiveImportSummary(result) {
  const imported = (result.imported || []).length;
  const skipped = (result.skipped || []).length + (result.skipped_full || []).length;
  const restored = [
    [(result.restored_trash || []).length, "trash entry", "trash entries"],
    [(result.restored_templates || []).length, "template", "templates"],
  ].filter(([count]) => count).map(([count, singular, plural]) => `${count} ${count === 1 ? singular : plural}`);
  if (result.restored_catalog) restored.push("catalog metadata");
  return `${imported} ${imported === 1 ? "skill" : "skills"} imported.` +
    (restored.length ? ` Restored ${restored.join(", ")}.` : "") +
    (skipped ? ` ${skipped} skipped.` : "");
}

window.SkillManagerDomain = Object.freeze({
  enc,
  api,
  post,
  apiBlob,
  saveBlob,
  discardReview,
  batchPlan,
  observeRecord,
  observedStateFor,
  numberFormatter,
  dateFormatter,
  formatNumber,
  formatDate,
  renderMarkdown,
  formatCompat,
  formatTools,
  syncRecoveryNotice,
  archiveDownloadError,
  archiveImportPlaces,
  archiveImportActions,
  archiveImportPlanValid,
  archiveImportHasChanges,
  archiveImportSummary,
});
}());
