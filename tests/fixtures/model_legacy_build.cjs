/* Reference copy of Sneck's pre-optimisation Model.build and the helpers it
 * uses, kept verbatim from the baseline model.js. The equivalence test loads
 * this beside the shipped model.js and compares their output on a generated
 * library; it is never loaded by the app. */
"use strict";
const D = globalThis.__legacyDomain;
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
    for (const r of Array.isArray(records) ? records : []) {
      const name = String(r.name || "");
      if (!name) continue;
      const key = name + "\u0000" + String(r.physical_path || r.path || r.scope);
      const copy = copyOf(r);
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
    return skills;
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

  /* One vote per physical document, in displayed column order. */
  function squareCamps(row, agents) {
    const copies = [];
    const seen = new Set();
    for (const agent of agents || row.squareAgents || []) {
      for (const copy of squareCopies(row, agent)) {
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

  function squareEvidence(row, agents) {
    const columns = agents || row.squareAgents || [];
    const unknown = columns.some((column) => squareCopies(row, column).some(
      (copy) => copy.state !== "broken" && copy.state !== "link" && !copy.hash));
    const camps = unknown ? [] : squareCamps(row, columns);
    return { unknown, camps, total: camps.reduce((n, group) => n + group.length, 0) };
  }

  function squareStatusFromEvidence(row, agent, busy, evidence) {
    const id = typeof agent === "string" ? agent : agent.id;
    if (busy && busy.has(`${row.name}:${id}`)) return "working";
    const copies = squareCopies(row, agent);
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
    const evidence = squareEvidence(row, columns);
    return columns.map((agent) => squareStatusFromEvidence(row, agent, busy, evidence));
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
    const mine = skills.filter((s) => s.status !== STATUS.note && s.copies.some((c) => c.scope === agent.id));
    const copyIn = (s) => s.copies.find((c) => c.scope === agent.id);
    const on = mine.filter((s) => copyIn(s).state === "on");
    const tokens = on.reduce((n, s) => n + (copyIn(s).tokens || 0), 0);
    const differing = mine.filter((s) => s.differing.some((c) => c.scope === agent.id));
    const broken = mine.filter((s) => copyIn(s).state === "broken" && s.status === STATUS.bad);
    const pct = agent.limit ? Math.round((tokens / agent.limit) * 1000) / 10 : 0;
    const links = mine.filter((s) => copyIn(s).state === "link");
    const key = broken.length ? "bad" : differing.length ? "warn" : "ok";
    return { id: agent.id, agent, mine, on, tokens, differing, broken, links, pct, key, over: pct > suggested };
  }

  /* ---------- Problems (the Inbox) ---------- */
  function problems(skills, agents, infos, suggested) {
    const name = (id) => (agents.find((a) => a.id === id) || { name: id }).name;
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
    const skills = buildSkills(records, agents);
    const columns = tableAgents(agents);
    const squares = new Map();
    for (const record of Array.isArray(records) ? records : []) {
      const name = String(record.name || "");
      if (!name) continue;
      if (!squares.has(name)) squares.set(name, new Map());
      const copy = copyOf(record);
      const key = `${copy.scope}\u0000${copy.path || copy.scope}`;
      const prior = squares.get(name).get(key);
      if (!prior || (prior.readOnly && !copy.readOnly)) squares.get(name).set(key, copy);
    }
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


module.exports = { build, squareStatuses, squareCamps, tableAgents };
