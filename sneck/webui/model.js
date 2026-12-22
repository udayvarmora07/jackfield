/* Sneck — pure data model (no DOM, no network).
 *
 * Turns the API's observations into the vocabulary the new interface speaks:
 * agents, skills, copies, status, problems. Nothing here asserts more than the
 * filesystem reported: there is no "newest" version (the tool has no version
 * order), so a skill whose copies differ is "Copies differ" and the reference
 * copy is the one most places hold, never an elected winner.
 */
"use strict";

(function () {
  const D = window.SkillManagerDomain;

  /* ---------- Small helpers ---------- */
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
  const join = (a) => (a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1]);
  const BATCH_LIMIT = 500;
  const words = (tokens) => Math.round((tokens * 0.75) / 10) * 10;

  /* ---------- Agents ---------- */
  const AGENT_MARKS = new Map([
    ["claude-code", "CC"], ["codex", "CX"], ["opencode", "OC"], ["cursor", "Cursor"],
    ["gemini", "Gemini"], ["antigravity", "Antigravity"], ["commandcode", "Command Code"], ["agents", "SH"],
  ]);
  const projectScope = (id) => id === "project" || String(id).startsWith("project-");

  function markFor(id) {
    id = String(id);
    if (projectScope(id)) return "PJ";
    if (id.startsWith("custom-")) return "Custom agent";
    return AGENT_MARKS.get(id) || null;
  }

  function initialsOf(label) {
    const parts = String(label || "?").split(/[\s_-]+/).filter(Boolean);
    return ((parts[0] || "?")[0] + (parts[1] ? parts[1][0] : (parts[0] || "?")[1] || "")).toUpperCase();
  }
  /* The reading window the share is measured against. The tool cannot know the
   * model behind an agent, so this is a stated assumption, not an observation. */
  const WINDOW_BY_CONSUMER = { codex: 400000, "claude-code": 1000000, gemini: 1000000 };
  const DEFAULT_WINDOW = 1000000;

  function homePath(p) {
    const home = String(p || "").match(/^\/home\/[^/]+|^\/Users\/[^/]+/);
    return home ? "~" + p.slice(home[0].length) : p;
  }

  function buildAgents(scopes) {
    const out = [];
    for (const s of Array.isArray(scopes) ? scopes : []) {
      const kind = String(s.kind || "");
      if (s.exists === false || (kind !== "agent" && kind !== "global" && kind !== "project")) continue;
      out.push({
        id: s.id, name: scopeName(s.id, s.label, kind), kind,
        formerly: s.formerly || "", initials: initialsOf(s.label || s.id), mark: markFor(s.id), path: homePath(s.path || ""),
        limit: WINDOW_BY_CONSUMER[s.consumer || s.id] || DEFAULT_WINDOW,
        library: kind === "global", writable: s.writable !== false && s.availability !== "read-only",
      });
    }
    return out;
  }

  /* ---------- Copies and skills ---------- */
  const BROKEN_WHY = {
    linked: ["Linked outside its folder", "This is a shortcut to a folder outside the agent's skills folder. The app does not follow it, so a write could never land somewhere unexpected.", "Copy the real folder into the skills folder instead of linking it."],
    unaddressable: ["Unusual folder name", "The app cannot address this entry using its supported skill names. Agent loading is not checked.", "Rename the folder to lowercase words joined by hyphens."],
    invalid: ["Can't be read", "The app cannot parse this skill's document. Agent loading is not checked.", "Replace it with a working copy, or repair the top of the file by hand: it starts with a line of three dashes, then name: and description: lines, then three dashes again. Sneck looks again when you come back."],
    undecodable: ["Not readable text", "The file is not saved as UTF-8 text. This screen offers manual repair because text Undo cannot restore its original bytes.", "Keep a copy of the original file, then open it in a text editor and save it as UTF-8."],
    malformed: ["Can't be read", "The app cannot parse this skill's document. Agent loading is not checked.", "Replace it with a working copy, or repair the top of the file by hand: it starts with a line of three dashes, then name: and description: lines, then three dashes again. Sneck looks again when you come back."],
  };

  function copyOf(record) {
    /* observedStateFor() ranks `invalid` above `linked`, but a refused symlink
     * is shown as linked: the agent reads it, this app will not follow it, so
     * "Linked elsewhere" is the truer description. */
    const obs = D.observeRecord(record);
    const undecodable = /utf-?8|codec|decode/i.test(String(record.decode_error || ""));
    const state = obs.linkEscape ? "linked" : obs.notAddressable ? "unaddressable" : undecodable ? "undecodable" : D.observedStateFor(record);
    /* A refused symlink is not a damaged skill. This tool will not follow it;
     * the target and agent loading remain unobserved. */
    const broken = state === "invalid" || state === "malformed" || state === "unaddressable" || state === "undecodable";
    const linked = state === "linked";
    /* SCOPE-2: a link into another managed scope root is read read-only. It is
     * a readable copy in another managed root; effective loading is unknown. It is
     * not the agent's own copy, so nothing here may toggle or edit it. */
    const readOnly = !!obs.linkFollowed;
    /* The list request omits document bodies, so an absent `body` key means
     * "not loaded yet", never "empty document". Keep the two apart. */
    const bodyLoaded = Object.prototype.hasOwnProperty.call(record, "body") && typeof record.body === "string";
    return {
      name: String(record.name || ""),
      scope: record.scope, label: scopeName(record.scope, record.scope_label),
      state: broken ? "broken" : linked ? "link" : state === "disabled" ? "off" : "on",
      kind: broken || linked ? state : "", hash: broken || linked ? "" : String(record.content_hash || ""),
      tokens: record.tokens || 0, path: record.physical_path || record.path || "",
      /* Where a followed link's document actually lives, and the fact that it
       * must not be written through this scope. */
      readOnly, linkFrom: readOnly ? String(record.link_target_root || "") : "",
      linkedTo: readOnly ? String(record.linked_to || "") : "",
      body: bodyLoaded ? record.body : "", bodyLoaded,
      description: record.description || "", record,
    };
  }

  /* Reference = the content most readable copies hold. A tie is reported as
   * ambiguous so the interface asks instead of guessing. Physical aliases are
   * separate scope views, but one physical document gets one vote. */
  function reference(copies, agentOrder) {
    const physical = new Map();
    for (const copy of copies) {
      if (copy.state === "broken" || !copy.hash) continue;
      const key = String(copy.path || copy.record.physical_path || copy.record.path || copy.scope);
      const existing = physical.get(key);
      if (!existing || (existing.readOnly && !copy.readOnly) ||
          (existing.readOnly === copy.readOnly && agentOrder(copy.scope) < agentOrder(existing.scope))) {
        physical.set(key, copy);
      }
    }
    const readable = [...physical.values()];
    const tally = new Map();
    for (const c of readable) tally.set(c.hash, (tally.get(c.hash) || []).concat(c));
    const groups = [...tally.values()].sort((a, b) => b.length - a.length || agentOrder(a[0].scope) - agentOrder(b[0].scope));
    if (!groups.length) return { hash: "", holders: [], ambiguous: false, groups: [] };
    const ambiguous = groups.length > 1 && groups[0].length === groups[1].length;
    return { hash: groups[0][0].hash, holders: groups[0], ambiguous, groups };
  }

  /* A dot-prefixed or file-like entry (".system", "README.md") in a skills folder
   * is not a skill; agents ignore it, so it is a note, never an error. */
  const NOT_A_SKILL = /^\.|\.[A-Za-z0-9]{1,5}$/;

  const STATUS = {
    bad: { key: "bad", label: "Can't be read", icon: "bad", rank: 0 },
    warn: { key: "warn", label: "Copies differ", icon: "warn", rank: 1 },
    ok: { key: "ok", label: "Working", icon: "ok", rank: 2 },
    linked: { key: "linked", label: "Linked elsewhere", icon: "info", rank: 2 },
    note: { key: "note", label: "Not a skill", icon: "info", rank: 2 },
    off: { key: "off", label: "Turned off", icon: "off", rank: 3 },
  };

  function buildSkills(records, agents) {
    const order = new Map(agents.map((a, i) => [a.id, i]));
    const rank = (id) => (order.has(id) ? order.get(id) : 99);
    const byName = new Map();
    const seen = new Map();
    /* The square view addresses copies by scope + path, not by the physical
     * path used to collapse duplicates above. Both views are built from the
     * *same* copyOf() result in this one pass: the second pass used to call
     * copyOf() again for every record, which repeated the observation work
     * and the scope-name formatting for the whole library. */
    const squares = new Map();
    for (const r of Array.isArray(records) ? records : []) {
      const name = String(r.name || "");
      if (!name) continue;
      const key = name + "\u0000" + String(r.physical_path || r.path || r.scope);
      const copy = copyOf(r);
      let byScope = squares.get(name);
      if (!byScope) { byScope = new Map(); squares.set(name, byScope); }
      const squareKey = `${copy.scope}\u0000${copy.path || copy.scope}`;
      const prior = byScope.get(squareKey);
      /* The square view gets its own object: buildSkills names distinct texts
       * by adding `version` to its copies, and the square copies never had
       * that field. A shallow copy keeps the two views independent while
       * sharing the observed record and its strings. */
      if (!prior || (prior.readOnly && !copy.readOnly)) byScope.set(squareKey, { ...copy });
      const previous = seen.get(key) || [];
      const sameScope = previous.find((item) => item.copy.scope === copy.scope);
      if (sameScope) {
        if (sameScope.copy.readOnly && !copy.readOnly) {
          byName.get(name)[sameScope.index] = copy;
          sameScope.copy = copy;
        }
        continue;
      }
      /* Preserve one followed link row per agent so that agent-specific views
       * reflect what that consumer loads. Ordinary duplicate-root observations
       * still collapse, and a real row is retained beside any link aliases. */
      if (previous.length && !copy.readOnly && previous.some((item) => !item.copy.readOnly)) continue;
      if (!byName.has(name)) byName.set(name, []);
      const copies = byName.get(name);
      previous.push({ index: copies.length, copy });
      seen.set(key, previous);
      copies.push(copy);
    }
    const skills = [];
    for (const [name, copies] of byName) {
      copies.sort((a, b) => rank(a.scope) - rank(b.scope));
      const ref = reference(copies, rank);
      const fileLike = NOT_A_SKILL.test(name) && copies.every((c) => c.state === "broken" && D.observeRecord(c.record).notAddressable);
      const status = fileLike ? STATUS.note : copies.some((c) => c.state === "broken") ? STATUS.bad
        : !copies.some((c) => c.state === "on" || c.state === "link") ? STATUS.off
        : ref.groups.length > 1 ? STATUS.warn
        : copies.some((c) => c.state === "link") ? STATUS.linked : STATUS.ok;
      /* Name each distinct text: A is the one most places hold. This answers the
       * question users ask most, "which copy does each agent have". */
      const versionByHash = new Map();
      ref.groups.forEach((g, i) => {
        const version = String.fromCharCode(65 + Math.min(i, 25));
        versionByHash.set(g[0].hash, version);
        for (const c of g) c.version = version;
      });
      for (const c of copies) if (!c.version && versionByHash.has(c.hash)) c.version = versionByHash.get(c.hash);
      const pick = (ref.holders[0] || copies.find((c) => c.state !== "broken" && !c.readOnly) || copies[0]);
      const category = (copies.map((c) => c.record.category).find((c) => c && c !== "uncategorized")) || "";
      skills.push({
        name, copies, status, ref, category,
        description: (pick.description || copies.map((c) => c.description).find(Boolean) || ""),
        tokens: pick.tokens || 0, primary: pick,
        differing: ref.hash ? copies.filter((c) => c.state !== "broken" && c.hash && c.hash !== ref.hash) : [],
        broken: copies.filter((c) => c.state === "broken"),
        tools: copies.filter((c) => !agents.find((a) => a.id === c.scope && a.library)),
      });
    }
    skills.sort((a, b) => a.name.localeCompare(b.name));
    return { skills, squares };
  }

  /* The approved boards' column order: the best-known agents, then other and custom
   * agents, then the Shared folder, then the project. */
  const COLUMN_ORDER = ["claude-code", "codex", "opencode", "cursor"];
  function columnRank(agent) {
    if (agent.kind === "project") return 7;
    if (agent.id === "agents") return 6;
    if (String(agent.id).startsWith("custom-")) return 5;
    const known = COLUMN_ORDER.indexOf(agent.id);
    return known < 0 ? 4 : known;
  }

  /* A project may expose several agent-specific folders in one column. */
  function tableAgents(agents) {
    const result = [];
    for (const agent of agents || []) {
      if (agent.library) continue;
      if (agent.kind !== "project") { result.push(agent); continue; }
      let project = result.find((a) => a.id === "project" && a.scopes);
      if (!project) {
        project = { ...agentMark("project"), kind: "project", scopes: [], path: agent.path, writable: agent.writable };
        result.push(project);
      }
      project.scopes.push(agent.id);
    }
    return result.sort((a, b) => columnRank(a) - columnRank(b));
  }

  const scopeIds = (agent) => typeof agent === "string" ? [agent] : (agent.scopes || [agent.id]);
  const squareCopies = (row, agent) => (row.squareCopies || row.copies || []).filter((c) => scopeIds(agent).includes(c.scope));

  /* One vote per physical document, in displayed column order. `byColumn`
   * holds the already-filtered copies for each column in that same order, so
   * a whole table's rows can be checked without re-filtering the row's copies
   * once for the evidence and again for every square. */
  function campsOf(byColumn) {
    const copies = [];
    const seen = new Set();
    for (const columnCopies of byColumn) {
      for (const copy of columnCopies) {
        if (copy.state === "broken" || copy.state === "link" || !copy.hash) continue;
        const path = copy.path || (copy.record && (copy.record.physical_path || copy.record.path)) || copy.scope;
        if (!seen.has(path)) { seen.add(path); copies.push(copy); }
      }
    }
    const groups = new Map();
    for (const copy of copies) {
      if (!groups.has(copy.hash)) groups.set(copy.hash, []);
      groups.get(copy.hash).push(copy);
    }
    return [...groups.values()].sort((a, b) => b.length - a.length);
  }

  function squareCamps(row, agents) {
    const columns = agents || row.squareAgents || [];
    return campsOf(columns.map((agent) => squareCopies(row, agent)));
  }

  /* The setting values that switch a skill off; the table and the Why screen read the same set. */
  const settingBlocks = new Set(["disabled", "off", "deny"]);

  function settingsStatus(copy) {
    const native = (copy.record || {}).native_state;
    // Agents without a settings reader do not imply that a settings check failed.
    if (!native) return "on";
    const sources = Array.isArray(native.sources) ? native.sources : [];
    const disables = (value) => settingBlocks.has(value);
    if (disables(native.observed_setting)) return "settings";
    if (native.observed_setting == null && sources.some((s) => disables(s.declared))) {
      if (native.consumer === "opencode" && sources.some((s) => ["allow", "ask"].includes(s.declared))) return "unknown";
      return "settings";
    }
    if (sources.some((s) => !["ok", "missing", "unobserved"].includes(s.status))) return "unknown";
    return "on";
  }

  function evidenceOf(byColumn) {
    const unknown = byColumn.some((copies) => copies.some(
      (copy) => copy.state !== "broken" && copy.state !== "link" && !copy.hash));
    const camps = unknown ? [] : campsOf(byColumn);
    return { unknown, camps, total: camps.reduce((n, group) => n + group.length, 0) };
  }

  function squareEvidence(row, agents) {
    const columns = agents || row.squareAgents || [];
    return evidenceOf(columns.map((agent) => squareCopies(row, agent)));
  }

  function squareStatusFromEvidence(row, agent, busy, evidence, copies) {
    const id = typeof agent === "string" ? agent : agent.id;
    if (busy && busy.has(`${row.name}:${id}`)) return "working";
    if (!copies) copies = squareCopies(row, agent);
    if (!copies.length) return "missing";
    if (copies.some((c) => c.state === "broken" || c.state === "link")) return "unreadable";
    const hashes = new Set(copies.map((c) => c.hash));
    if (hashes.size !== 1) return "unknown";
    if (hashes.has("")) return copies.every((c) => c.state === "off") ? "off" : "unknown";
    const { unknown, camps, total } = evidence;
    if (unknown) return "unknown";
    if (camps.length === 2 && camps[0].length === camps[1].length) {
      return camps[0][0].hash === copies[0].hash ? "version-1" : "version-2";
    }
    if (camps.length > 1 && camps[0].length <= total / 2) return "unknown";
    if (camps.length > 1 && copies[0].hash !== camps[0][0].hash) return "different";
    if (copies.some((c) => c.state === "off")) return copies.every((c) => c.state === "off") ? "off" : "unknown";
    const statuses = copies.map(settingsStatus);
    return statuses.includes("settings") ? "settings" : statuses.includes("unknown") ? "unknown" : "on";
  }

  function squareStatus(row, agent, busy, agents) {
    return squareStatusFromEvidence(row, agent, busy, squareEvidence(row, agents));
  }

  function squareStatuses(row, agents, busy) {
    const columns = agents || row.squareAgents || [];
    const byColumn = columns.map((agent) => squareCopies(row, agent));
    const evidence = evidenceOf(byColumn);
    return columns.map((agent, index) => squareStatusFromEvidence(row, agent, busy, evidence, byColumn[index]));
  }

  function rowVerdict(row, agents, busy, statuses) {
    const columns = agents || row.squareAgents || [];
    const states = statuses || squareStatuses(row, columns, busy);
    const find = (key) => columns[states.indexOf(key)];
    if (find("unreadable")) return `${find("unreadable").name}’s file can’t be read`;
    if (find("different")) return `${find("different").name} has a different copy`;
    if (states.some((s) => s === "version-1" || s === "version-2")) return "Two versions, evenly split";
    if (find("settings")) return `Off in ${find("settings").name} settings`;
    if (states.includes("unknown") || states.includes("working")) return "Some places could not be checked";
    const on = states.filter((s) => s === "on").length;
    const off = states.filter((s) => s === "off").length;
    if (off && !on) return "Off everywhere";
    if (off) return `On in ${on}, off in ${off}`;
    if (!on) return "No copies in tracked places";
    if (on === 1) return `Only in ${find("on").name}`;
    return `Same copy in ${plural(on, "place")}`;
  }

  function attentionItems(rows, agents, busy, statusesByRow) {
    const items = [];
    for (const row of rows || []) {
      const columns = agents || row.squareAgents || [];
      let split = false;
      const statuses = statusesByRow?.get(row) || squareStatuses(row, columns, busy);
      for (const [index, agent] of columns.entries()) {
        const type = statuses[index];
        if (type === "version-1" || type === "version-2") split = true;
        if (type === "unreadable" || type === "different") {
          items.push({ id: `${row.name}:${agent.id}:${type}`, type, name: row.name, agent, row });
        }
      }
      if (split) items.push({ id: `${row.name}:split`, type: "split", name: row.name, agent: null, row });
    }
    return items;
  }

  /* ---------- Per-agent summary ---------- */
  function agentInfo(agent, skills, suggested) {
    /* One walk of the library per agent. The previous version filtered the
     * skills five times and re-found the agent's copy on every filter, so a
     * library of thousands of skills paid roughly five scans and five copy
     * lookups per row for facts that come from the same copy. The arrays are
     * filled in the same order as those filters produced them. */
    const mine = [], on = [], differing = [], broken = [], links = [];
    let tokens = 0;
    for (const s of skills) {
      if (s.status === STATUS.note) continue;
      let copy = null;
      for (const c of s.copies) if (c.scope === agent.id) { copy = c; break; }
      if (!copy) continue;
      mine.push(s);
      if (copy.state === "on") { on.push(s); tokens += copy.tokens || 0; }
      if (s.differing.some((c) => c.scope === agent.id)) differing.push(s);
      if (copy.state === "broken" && s.status === STATUS.bad) broken.push(s);
      if (copy.state === "link") links.push(s);
    }
    const pct = agent.limit ? Math.round((tokens / agent.limit) * 1000) / 10 : 0;
    const key = broken.length ? "bad" : differing.length ? "warn" : "ok";
    return { id: agent.id, agent, mine, on, tokens, differing, broken, links, pct, key, over: pct > suggested };
  }

  /* ---------- Problems (the Inbox) ---------- */
  function problems(skills, agents, infos, suggested) {
    const names = new Map();
    for (const a of agents) if (!names.has(a.id)) names.set(a.id, a.name);
    const name = (id) => names.has(id) ? names.get(id) : id;
    const out = [];
    for (const s of skills) {
      if (s.status === STATUS.note) {
        out.push({ id: "note:" + s.name, key: "info", skill: s.name, agents: s.broken.map((c) => c.scope),
          title: `“${s.name}” looks like a file or system folder, not a skill`, short: "Not a skill",
          text: "Agents ignore entries like this, so nothing is broken. You can leave it where it is.", action: "Got it" });
      } else if (s.status.key === "bad") {
        const repairable = (c) => c.kind === "invalid" || c.kind === "malformed";
        const b = s.broken.find((c) => !repairable(c)) || s.broken[0];
        const why = BROKEN_WHY[b.kind] || BROKEN_WHY.invalid;
        const good = s.copies.find((c) => !c.readOnly && c.hash && (c.state === "on" || c.state === "off"))
          || s.copies.find((c) => c.hash && (c.state === "on" || c.state === "off"));
        const fixable = !!good && s.broken.every(repairable);
        const sole = !good;
        out.push({
          id: "bad:" + s.name, key: "bad", skill: s.name, agents: s.broken.map((c) => c.scope), kind: b.kind,
          title: sole ? `No agent can read “${s.name}”` : `${name(b.scope)} can’t read “${s.name}”`,
          short: why[0], text: why[1], how: why[2],
          /* Only a damaged document can be replaced from a working copy; the
           * other kinds need a change on disk the app does not make. */
          fixable, source: good ? good.scope : "",
          action: fixable ? `Replace with ${name(good.scope)}'s copy` : "Show me how",
        });
      } else if (s.status.key === "warn") {
        const targets = s.differing.filter((c) => !c.readOnly).map((c) => c.scope);
        const names = targets.map(name);
        out.push({
          id: "warn:" + s.name, key: "warn", skill: s.name, agents: targets, ambiguous: s.ref.ambiguous,
          title: `${join(names)} ${names.length === 1 ? "has a different copy" : "have different copies"} of “${s.name}”`,
          short: "Copies differ",
          text: `Your agents hold different versions of this skill, so they may behave differently until the copies match.`,
          action: `Make ${names.length === 1 ? names[0] + "'s copy" : names.length + " copies"} match`,
        });
      }
    }
    for (const inf of infos) {
      if (inf.agent.library || !inf.over || !inf.on.length) continue;
      out.push({
        id: "space:" + inf.id, key: "info", agent: inf.id, space: true,
        title: `${inf.agent.name}'s skills would fill ${inf.pct}% of a reading window`,
        short: "Suggestion",
        text: `If every skill were read in full, that leaves little room for your code. Turning off skills you rarely use in ${inf.agent.name} frees space.`,
        action: "Done",
      });
    }
    for (const inf of infos) {
      if (inf.agent.library || !inf.links.length) continue;
      out.push({
        id: "link:" + inf.id, key: "info", agent: inf.id,
        title: `${inf.agent.name} has ${plural(inf.links.length, "skill")} linked from outside its folder`,
        short: "For your information",
        text: "These are shortcuts to folders elsewhere. This app does not follow them, so their contents and agent loading are unobserved; it cannot compare or edit them.",
        action: "Got it",
      });
    }
    const rank = { bad: 0, warn: 1, info: 2 };
    return out.sort((a, b) => rank[a.key] - rank[b.key] || a.title.localeCompare(b.title));
  }

  function build(records, scopes, opts) {
    const suggested = (opts && opts.suggested) || 100;
    const agents = buildAgents(scopes);
    const { skills, squares } = buildSkills(records, agents);
    const columns = tableAgents(agents);
    for (const row of skills) {
      row.squareAgents = columns;
      row.squareCopies = [...squares.get(row.name).values()];
    }
    const infos = agents.map((a) => agentInfo(a, skills, suggested));
    const real = infos.filter((i) => !i.agent.library && i.mine.length);
    return {
      agents, skills, infos, suggested,
      rooms: real, problems: problems(skills, agents, infos, suggested),
      byName: new Map(skills.map((s) => [s.name, s])),
      agent: (id) => agents.find((a) => a.id === id),
      info: (id) => infos.find((i) => i.id === id),
    };
  }

  /* ---------- Line diff (LCS) ---------- */
  const MAX_DIFF_CELLS = 4000000;
  function diffLines(a, b, includeEmpty = false) {
    const n = a.length, m = b.length;
    if (n * m > MAX_DIFF_CELLS) { return [...a.map((x) => ({ t: "del", x })), ...b.map((x) => ({ t: "add", x }))].filter((l) => l.x.trim()); }
    const dp = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    const out = []; let i = 0, j = 0;
    while (i < n && j < m) {
      if (a[i] === b[j]) { out.push({ t: "same", x: a[i] }); i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) out.push({ t: "del", x: a[i++] });
      else out.push({ t: "add", x: b[j++] });
    }
    while (i < n) out.push({ t: "del", x: a[i++] });
    while (j < m) out.push({ t: "add", x: b[j++] });
    return includeEmpty ? out : out.filter((l) => l.x.trim());
  }
  /* Preserve Markdown, whitespace and document line numbers. A replacement
   * occupies one row in split view, with its deletion first in unified view. */
  function documentPreview(before, after, limit = 48) {
    if (before === after) return { status: "same" };
    const a = before.split(/\r?\n/), b = after.split(/\r?\n/);
    const oversizedLine = (line) => line.length > 4096;
    if (a.length * b.length > MAX_DIFF_CELLS || a.some(oversizedLine) || b.some(oversizedLine)) return { status: "too-large" };
    const diff = diffLines(a, b, true);
    const rows = [], removed = [], added = [];
    let oldLine = 0, newLine = 0, total = 0;
    const append = (row) => {
      total++;
      if (rows.length < limit) rows.push(row);
    };
    const flush = () => {
      for (let i = 0; i < Math.max(removed.length, added.length); i++) {
        append({ before: removed[i], after: added[i] });
      }
      removed.length = 0;
      added.length = 0;
    };
    for (const [i, line] of diff.entries()) {
      if (line.t === "del") removed.push({ number: ++oldLine, text: line.x, kind: "del" });
      else if (line.t === "add") added.push({ number: ++newLine, text: line.x, kind: "add" });
      else {
        flush();
        oldLine++;
        newLine++;
        if (line.x.trim() && diff[i + 1] && diff[i + 1].t !== "same") {
          append({ before: { number: oldLine, text: line.x, kind: "same" },
            after: { number: newLine, text: line.x, kind: "same" }, context: true });
        }
      }
    }
    flush();
    return total ? { status: "changes", rows, omitted: total - rows.length } : { status: "line-endings" };
  }

  /* ---------- Escaped Markdown (with optional highlighted lines) ---------- */
  function stripFrontmatter(text) {
    const m = String(text).match(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/);
    return m ? String(text).slice(m[0].length) : String(text);
  }
  /* Short excerpts for choosing between versions of one skill. Starts at the
   * first line where the versions disagree (one line of context before it), so
   * cards for different files never show the same opening lines. Identical
   * instruction text gives empty excerpts: the difference is elsewhere (front
   * matter or supporting files). */
  function differingExcerpts(texts, count = 3) {
    const lines = texts.map((t) => stripFrontmatter(t).trim().split(/\r?\n/));
    const longest = Math.max(0, ...lines.map((l) => l.length));
    let at = 0;
    while (at < longest && lines.every((l) => l[at] === lines[0][at])) at++;
    if (at >= longest) return texts.map(() => "");
    const from = Math.max(0, at - 1);
    return lines.map((l) => (from > 0 ? "…\n" : "") + (l.slice(from, from + count).join("\n") || "(no more text)"));
  }
  /* The "Does it help?" lines on a skill page, from the eval answer of /api/validate.
   * `canRun` is false when the folder has no usable test cases. */
  const EVAL_VERDICTS = { helps: "The skill helped.", "not-needed": "It passes without the skill too, so the skill may no longer be needed.",
    "no-gain": "No difference with the skill.", hurts: "Worse with the skill." };
  function testResultText(latest) {
    if (latest.with_skill_pass_rate === null) return "The last run had nothing to grade.";
    const passed = (rate, total) => `${Math.round(rate * total)} of ${plural(total, "case")}`;
    let text = `With the skill, ${passed(latest.with_skill_pass_rate, latest.cases)} passed`;
    if (latest.without_skill_pass_rate !== null) text += `; without it, ${passed(latest.without_skill_pass_rate, latest.without_skill_cases)}`;
    return [text + ".", EVAL_VERDICTS[latest.verdict]].filter(Boolean).join(" ");
  }
  function testSummary(evals) {
    if (!evals.present) return { canRun: false, latest: null,
      text: "No test cases yet. To compare runs with and without this skill, add them to evals/evals.json in its folder." };
    const broken = evals.issues.find((issue) => issue.level === "error");
    if (broken || !evals.cases.length) return { canRun: false, latest: null,
      text: "The test cases in evals/evals.json can’t be used" + (broken ? `: ${broken.message}` : ": it lists none.") };
    const latest = evals.latest || null;
    return { canRun: true, latest,
      text: latest ? testResultText(latest) : `${plural(evals.cases.length, "test case")}. No saved result yet.` };
  }
  function renderDoc(src, marks) {
    return D.renderMarkdown(src, { liveLinks: false, marks });
  }

  /* The canonical skill-name rule, as the backend enforces it. */
  const NAME_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;
  const MAX_NAME = 64;
  const MAX_DESCRIPTION = 1024;
  const validName = (n) => typeof n === "string" && n.length <= MAX_NAME && NAME_RE.test(n);
  /* Code points, as the backend counts: an emoji is 1, not the 2 that .length reports. */
  const textLength = (s) => Array.from(String(s)).length;

  /* Match observed facade copies to the existing documented root inventory.
   * No filesystem walk, precedence winner, or runtime invocation is inferred. */
  function consumerDiscovery(name, records, scopes, adapters) {
    const normalize = (value) => String(value || "").replace(/\\/g, "/").replace(/\/+$/, "");
    const scopeRows = Array.isArray(scopes) ? scopes : [];
    const input = Array.isArray(records) ? records : [];
    const consumers = Array.isArray(adapters) ? adapters : [];
    const copies = input.slice(0, 10000).filter((r) => r && r.name === name);
    const partial = input.length > 10000 || scopeRows.length > 128 || consumers.length > 32;
    const rows = consumers.slice(0, 32).map((adapter) => {
      const roots = Array.isArray(adapter.candidate_roots) ? adapter.candidate_roots.slice(0, 64) : [];
      const match = (s, root) => {
        const path = normalize(s.path), rel = normalize(root.home_path || root.relative_path);
        if (root.scope) return s.id === root.scope;
        if (root.absolute_path) return path === normalize(root.absolute_path);
        if (root.home_path) return s.kind === "agent" && !!rel && path.endsWith("/" + rel);
        return !!root.relative_path && s.kind === "project" && !!rel && path.endsWith("/" + rel);
      };
      const scopeMappingUnknown = roots.some((root) => root.scope && !scopeRows.slice(0, 128).some((scope) => scope.id === root.scope));
      const within = (copy, scope, root) => {
        const base = normalize(scope.path), path = normalize(copy.path || copy.physical_path);
        if (!base || !path.startsWith(base + "/")) return false;
        const relative = path.slice(base.length + 1).split("/");
        if (relative.some((part) => !part || part === "." || part === "..")) return false;
        return relative.length === 1 || !!root.recursive || !!root.nested;
      };
      const held = copies.filter((copy) => scopeRows.slice(0, 128).some((scope) =>
        scope.id === copy.scope && roots.some((root) => match(scope, root) && within(copy, scope, root))));
      const unique = new Map();
      for (const copy of held) {
        const key = String(copy.physical_path || copy.path || copy.scope);
        if (!unique.has(key)) unique.set(key, copy);
      }
      const observed = [...unique.values()];
      const declarations = new Set();
      for (const copy of held) {
        if (copy.consumer !== adapter.id) continue;
        const sources = copy.native_state && copy.native_state.sources;
        for (const source of Array.isArray(sources) ? sources.slice(0, 32) : []) {
          if (typeof source.declared === "string") declarations.add(source.declared.slice(0, 128));
        }
      }
      return { id: String(adapter.id || "").slice(0, 128), label: String(adapter.label || adapter.id || "").slice(0, 128),
        observed: observed.length, disabled: observed.filter((copy) => copy.disabled).length,
        unreadable: observed.filter((copy) => copy.malformed || copy.document_missing || copy.link_escape || copy.decode_error).length,
        declarations: [...declarations].sort(), source: typeof (adapter.precedence || {}).evidence === "string" && /^https:\/\//.test(adapter.precedence.evidence) ? adapter.precedence.evidence : "",
        order: String((adapter.precedence || {}).status || "unknown"),
        scope_mapping_unknown: scopeMappingUnknown,
        partial: partial || scopeMappingUnknown || (Array.isArray(adapter.candidate_roots) && adapter.candidate_roots.length > 64),
      };
    });
    return { rows, partial: partial || rows.some((row) => row.partial), instances_observed: copies.length };
  }

  const squareLabels = Object.freeze({
    on: "On", off: "Off", settings: "Off in settings", missing: "Not here", different: "Different",
    unreadable: "Can't read", "version-1": "Version 1", "version-2": "Version 2",
    unknown: "Unknown", working: "Working…",
  });

  const toolGroups = [
    { key: "add", trackingId: "add-skills", trackingName: "Add skills", trackingText: "Install, Skill copies, Profiles, Templates and Update from folder.", label: "Add and organize", items: [
      { id: "project-skills", name: "Project skills", text: "Choose which skills a project uses. Sneck turns the others off there.", commandLabel: "Choose skills for a project" },
      { id: "rules-to-skills", name: "Move rules into skills", text: "See which parts of a long CLAUDE.md or AGENTS.md could be skills, and draft one.", commandLabel: "Move rules into skills" },
      { id: "install", name: "Install", text: "Bring skills in from the skills.sh registry, a package command or a local folder.", commandLabel: "Install" },
      { id: "instances", name: "Skill copies", text: "Select exact copies to manage files, tags and profiles." },
      { id: "profiles", name: "Profiles", text: "Save named sets of skills and switch them on together.", commandLabel: "Profiles" },
      { id: "templates", name: "Templates", text: "Keep starting documents for new skills.", commandLabel: "Templates" },
      { id: "source-update", name: "Update from folder", text: "Replace one exact copy with a newer folder, after a full review." },
    ] },
    { key: "inspect", trackingId: "check-setup", trackingName: "Check my setup", trackingText: "Quality, Where agents look and Doctor.", label: "Inspect and maintain", items: [
      { id: "problem-skill", name: "Find the problem skill", text: "If your agent got worse, turn skills off in one project, step by step, to find which one is behind it.", commandLabel: "Find the problem skill" },
      { id: "quality", name: "Quality", text: "Find broken documents, weak descriptions and copies that drifted apart.", commandLabel: "Quality and validation" },
      { id: "workspaces", name: "Where agents look", text: "See where each agent looks for skills and which folders exist.", commandLabel: "Where agents look" },
      { id: "doctor", name: "Doctor", text: "Check the library index and skill folders for problems." },
      { id: "settings", name: "Settings", text: "Theme, text size, number format, your AI service, the security scanner and index maintenance.", commandLabel: "Settings and index maintenance" },
    ] },
    { key: "ai", trackingId: "ai-assist", trackingName: "AI assist", trackingText: "AI actions on skill pages, in the editor, New skill, Needs attention and reviews.", label: "AI assist (your own key)", items: [
      { id: "ai-settings", name: "Connection", text: "Choose an AI service, set spending caps, and test that it answers.", commandLabel: "AI connection" },
      { id: "ai-ask", name: "Ask your library", text: "Ask which of your skills fits a task, in plain words. Only names and descriptions are sent.", commandLabel: "AI ask your library" },
      { id: "ai-draft", name: "Draft a skill", text: "Turn a brief into a skill, then validate and test it against the skills already in a scope.", commandLabel: "Draft a skill" },
      { id: "ai-concise", name: "Shorten a skill", text: "Propose a concise primary document and new references, then review the exact folder update.", commandLabel: "Shorten a skill" },
      { id: "ai-profile", name: "Suggest a profile", text: "Use project metadata to suggest an editable profile from existing skills.", commandLabel: "Suggest a profile" },
      { id: "ai-trigger", name: "Trigger test", text: "Simulate which skill your configured model selects from names and descriptions.", commandLabel: "AI trigger test" },
      { id: "ai-improve", name: "Improve a description", text: "Get rewrites that are re-tested and recommended only when they measurably help.", commandLabel: "AI improve description" },
      { id: "ai-budget", name: "Fit the listing budget", text: "Try shorter descriptions and compare how often your model picks each skill in a simulation.", commandLabel: "AI fit listing budget" },
      { id: "ai-evals", name: "Does it help?", text: "Run the same requests with and without a skill, then compare results against its test checks.", commandLabel: "AI eval runner" },
      { id: "ai-ablate", name: "Does it earn its place?", text: "Test a skill or one section by removing it; removal is proposed when results are not worse.", commandLabel: "AI ablate and retire" },
      { id: "ai-conflicts", name: "Contradiction check", text: "Find lines in CLAUDE.md and AGENTS.md that may disagree with each other or your skills.", commandLabel: "Contradiction check", localFirst: true },
      { id: "ai-overlap", name: "Overlap check", text: "Find skills that compete for the same requests or give conflicting instructions.", commandLabel: "AI overlap check" },
      { id: "ai-explain", name: "Explain risk findings", text: "Scan an installed skill for risky patterns, then get a second opinion that can only demote a finding.", commandLabel: "AI explain risk findings", localFirst: true },
      { id: "ai-port", name: "Porting notes", text: "See what changes when another agent reads a skill, from documented facts.", commandLabel: "AI porting notes", localFirst: true },
    ] },
  ].map((group) => Object.freeze({ ...group, items: Object.freeze(group.items.map((item) => Object.freeze(item))) }));
  const toolGroupAvailable = (groupsOn, key) => !groupsOn || groupsOn[key] !== false;
  const toolAlwaysAvailable = (id) => id === "settings" || id === "recovery-extra";
  const toolAvailable = (groupsOn, id) => {
    if (toolAlwaysAvailable(id)) return true;
    const group = toolGroups.find((item) => item.items.some((tool) => tool.id === id));
    return !group || toolGroupAvailable(groupsOn, group.key);
  };
  const toolItems = Object.freeze(toolGroups.flatMap((group) => group.items));
  const toolIds = Object.freeze(toolItems.map((item) => item.id));
  const toolById = new Map(toolItems.map((item) => [item.id, item]));
  const trackingTool = Object.freeze({ id: "tracking", name: "What to track",
    text: "Choose which agents, project folders and tool groups Sneck shows." });
  const advancedGroup = (key, label, text, sections) => Object.freeze({ key, label, text,
    sections: Object.freeze(sections.map(([heading, items]) => Object.freeze({ label: heading, items: Object.freeze(items) }))),
  });
  const toolsById = (...ids) => ids.map((id) => toolById.get(id));
  /* The Advanced page words some tools differently from the command palette. */
  const listed = (id, text, keywords = "") => Object.freeze({ ...toolById.get(id), text, keywords });
  const advancedGroups = Object.freeze([
    advancedGroup("add", "Add skills", "Bring in skills from outside, or start from a pattern.", [
      ["", [listed("project-skills", "Choose which skills this project needs. Sneck turns the others off here."),
        listed("rules-to-skills", "Long instruction files? See which parts could be skills, and draft one.", "CLAUDE.md AGENTS.md instructions rules long"),
        listed("install", "From the skills.sh registry, a package command or a folder."),
        listed("templates", "Starting layouts for new skills. Add your own."),
        listed("profiles", "Named sets of skills you can turn on together."),
        toolById.get("source-update"),
        listed("instances", "Every copy on disk. Select several and act on them at once.")]],
    ]),
    advancedGroup("inspect", "Check my setup", "Find out what’s wrong and why.", [
      ["", [listed("problem-skill", "Your agent got worse? Turn skills off in one project, step by step, to find the one behind it."),
        ...toolsById("quality", "workspaces", "doctor")]],
    ]),
    advancedGroup("ai", "AI assist", "Uses your own AI service. You see what’s sent first, every time.", [
      ["", toolsById("ai-settings")],
      ["Write", toolsById("ai-draft", "ai-improve", "ai-profile", "ai-port", "ai-ask")],
      ["Test", toolsById("ai-trigger", "ai-evals", "ai-ablate")],
      ["Shorten", toolsById("ai-concise", "ai-budget")],
      ["Find conflicts", toolsById("ai-conflicts", "ai-overlap", "ai-explain")],
    ]),
    advancedGroup("settings", "Settings", "Manage Sneck and choose what it shows.", [
      ["", [listed("settings", "Theme, text size, number format, index maintenance and the AI service.", "security scanner"), trackingTool]],
    ]),
  ]);
  /* The Advanced directory lists every group except AI assist: each AI action sits next to what it helps, and
   * the map below says where. `advancedGroups` stays whole because a switched-off tool still names its group. */
  const advancedDirectory = Object.freeze(advancedGroups.filter((group) => group.key !== "ai"));
  /* Where each AI action lives. `places` with an href are pages that need no skill chosen first; the rest are
   * on a skill's own page. Every action is still reachable by name from the search and by its old address. */
  const aiHomes = Object.freeze([
    ["Draft a skill", [["New skill", "#/new"]]],
    ["Edit with AI, Improve with AI", [["A skill’s editor"]]],
    ["Shorten, trigger test, Does it help?, Does it earn its place?", [["A skill’s page: Size and Testing"]]],
    ["Ask your library", [["Skills, when the filter finds nothing", "#/skills"]]],
    ["Overlap check", [["Needs attention", "#/attention"], ["A skill’s page: Similar skills"]]],
    ["Fit the listing budget", [["Quality", "#/advanced/quality"], ["Needs attention", "#/attention"]]],
    ["Explain risk findings", [["Quality", "#/advanced/quality"], ["A skill’s page"]]],
    ["Suggest a profile", [["Profiles", "#/advanced/profiles"], ["Add project", "#/settings/tracking/add-project"]]],
    ["Contradiction check", [["Where agents look", "#/advanced/workspaces"]]],
    ["Porting notes", [["Add to another agent, on a skill’s page"]]],
    ["Connection", [["Settings, under AI service", "#/settings"]]],
  ].map(([tools, places]) => Object.freeze({ tools, places: Object.freeze(places.map(([label, href]) => Object.freeze({ label, href: href || "" }))) })));

  /* Saved browser baselines compare observed primary documents only. Absence
   * from either scan is not proof of deletion, health, or package contents. */
  const documentBaseline = (() => {
    const maxInstances = 10000, maxChars = 2 * 1024 * 1024;
    const hex = (v) => typeof v === "string" && /^[0-9a-f]{64}$/.test(v);
    const fail = (message) => { throw new Error(message); };
    const object = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
    const keys = (v, expected) => object(v) && Object.keys(v).sort().join(",") === expected.slice().sort().join(",");
    function read(raw) {
      if (raw == null || raw === "") return null;
      if (typeof raw !== "string" || raw.length > maxChars) fail("Saved document baseline is invalid or too large.");
      let value;
      try { value = JSON.parse(raw); } catch (_) { fail("Saved document baseline is invalid."); }
      if (!keys(value, ["version", "context_id", "captured_at", "instances"]) || value.version !== 1 || !hex(value.context_id) ||
          typeof value.captured_at !== "string" || !Array.isArray(value.instances) || value.instances.length > maxInstances) fail("Saved document baseline is invalid.");
      const date = new Date(value.captured_at);
      if (!Number.isFinite(date.getTime()) || date.toISOString() !== value.captured_at) fail("Saved document baseline has an invalid date.");
      const seen = new Set();
      for (const pair of value.instances) {
        if (!Array.isArray(pair) || pair.length !== 2 || !hex(pair[0]) || !hex(pair[1]) || seen.has(pair[0])) fail("Saved document baseline has invalid document fingerprints.");
        seen.add(pair[0]);
      }
      return value;
    }
    function current(value) {
      if (!object(value) || !hex(value.context_id) || typeof value.partial !== "boolean" || !Array.isArray(value.instances) || value.instances.length > maxInstances) fail("Document scan is invalid.");
      const seen = new Set();
      const instances = value.instances.map((row) => {
        if (!object(row) || !hex(row.id) || !hex(row.content_hash) || typeof row.name !== "string" || row.name.length > 512 || typeof row.scope !== "string" || row.scope.length > 512 || seen.has(row.id)) fail("Document scan has invalid fingerprints.");
        seen.add(row.id);
        return { id: row.id, content_hash: row.content_hash, name: row.name, scope: row.scope };
      });
      return { context_id: value.context_id, instances, partial: value.partial };
    }
    function snapshot(envelope) {
      const hygiene = envelope && envelope.hygiene;
      const section = hygiene && hygiene.document_fingerprints;
      if (!section) fail("Document fingerprint evidence is unavailable.");
      if (!object(section) || section.version !== 1 || !["observed", "partial"].includes(section.status) || typeof section.coverage !== "string" || !Number.isSafeInteger(section.omitted) || section.omitted < 0 ||
          (hygiene.degraded != null && !Array.isArray(hygiene.degraded)) || (envelope.degraded != null && !Array.isArray(envelope.degraded)) ||
          (hygiene.summary != null && !object(hygiene.summary))) fail("Document fingerprint evidence is invalid.");
      return current({ context_id: section.context_id, instances: section.instances,
        partial: section.status !== "observed" || section.omitted > 0 || !!(hygiene.degraded || []).length || !!(hygiene.summary || {}).partial || !!(envelope.degraded || []).length });
    }
    function checkedBaseline(value) {
      if (value == null) return null;
      let raw;
      try { raw = JSON.stringify(value); } catch (_) { fail("Saved document baseline is invalid."); }
      return read(raw);
    }
    function compare(scan, baseline) {
      scan = current(scan); baseline = checkedBaseline(baseline);
      const result = { status: !baseline ? "missing" : baseline.context_id !== scan.context_id ? "other-context" : "compared", changed: [], changed_count: 0, compared_count: 0, unobserved_count: 0, partial: scan.partial };
      if (result.status !== "compared") return result;
      const previous = new Map(baseline.instances), observed = new Set();
      for (const row of scan.instances) {
        if (!previous.has(row.id)) continue;
        observed.add(row.id); result.compared_count++;
        if (previous.get(row.id) !== row.content_hash) {
          result.changed_count++;
          if (result.changed.length < 100) result.changed.push(row);
        }
      }
      result.unobserved_count = previous.size - observed.size;
      return result;
    }
    function merge(scan, baseline, capturedAt) {
      scan = current(scan); baseline = checkedBaseline(baseline);
      if (scan.partial) fail("Cannot save a partial document scan.");
      if (baseline && baseline.context_id !== scan.context_id) fail("Saved document baseline belongs to another context.");
      const entries = new Map(baseline ? baseline.instances : []);
      for (const row of scan.instances) entries.set(row.id, row.content_hash);
      if (entries.size > maxInstances) fail("Saved document baseline has too many documents.");
      const value = { version: 1, context_id: scan.context_id, captured_at: capturedAt, instances: [...entries].sort((a, b) => a[0].localeCompare(b[0])) };
      return read(JSON.stringify(value));
    }
    return Object.freeze({ maxInstances, maxChars, read, snapshot, compare, merge });
  })();

  function scopeName(id, label, kind) {
    if (id === "global" || kind === "global") return "Your library";
    if (id === "agents") return "Shared folder";
    if (kind === "project" || projectScope(id)) return "This project";
    return label || id;
  }

  /* One folder, for tools that list each folder on its own. A project can
   * have several skill folders (.claude, .agents, skills…), so each one keeps
   * its folder name after "This project". */
  function placeName(id, label, kind) {
    const name = scopeName(id, label, kind);
    if (id === "project" || !(kind === "project" || projectScope(id))) return name;
    const folder = String(label || "").replace(/^Project\s+/i, "").trim() || String(id).replace(/^project-/, "");
    return folder && folder !== name ? `${name} · ${folder}` : name;
  }

  /* Methods for a component with a `scopes` prop that prints places and counts. */
  const scopeMethods = Object.freeze({
    plural,
    scopeLabel(id) { if (!id) return ""; const scope = (this.scopes || []).find((s) => s.id === id); return placeName(id, scope?.label, scope?.kind); },
  });

  /* The mark for an agent the table may not list (What to track shows
   * untracked and custom agents too). Custom agents get a neutral badge. */
  function agentMark(id, label) {
    const name = scopeName(id, label);
    return { id, name, initials: initialsOf(name), mark: markFor(id) };
  }

  /* The optional frontmatter fields a SKILL.md form edits, with their labels. */
  const metadataFields = Object.freeze({ category: "Category", version: "Version", license: "License",
    compatibility: "Compatibility", allowed_tools: "Allowed tools" });
  const metadataOf = (source) => Object.fromEntries(Object.keys(metadataFields).map((key) => [key, source[key] || ""]));

  window.SkillsV2Model = Object.freeze({
    metadataFields, metadataOf,
    agentMark, scopeName, placeName, scopeMethods, settingBlocks, plural, join, words, homePath, BATCH_LIMIT, build, BROKEN_WHY, validName, NAME_RE, MAX_NAME, MAX_DESCRIPTION, textLength,
    aiHomes, advancedDirectory, tableAgents, squareCamps, squareStatus, squareStatuses, squareLabels, rowVerdict, attentionItems,
    toolGroups: Object.freeze(toolGroups), toolAvailable, toolAlwaysAvailable, toolGroupAvailable, toolItems, toolIds, advancedGroups, toolItem: (id) => toolById.get(id),
    diffLines, documentPreview, renderDoc, stripFrontmatter, differingExcerpts, testSummary, documentBaseline, consumerDiscovery,
  });
})();
