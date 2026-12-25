/* The skill checklist keeps filesystem observations and discovery evidence scoped to each place. */
"use strict";

(() => {
  const Jack = window.Sneck;
  const Domain = window.SkillManagerDomain;
  const consumers = new Set(["claude-code", "codex", "cursor", "opencode", "gemini", "antigravity", "commandcode"]);
  const listingConsumers = new Set(["claude-code", "codex", "antigravity"]);
  const sourceStatuses = new Set(["ok", "missing", "unobserved"]);
  const blocks = window.SkillsV2Model.settingBlocks;
  const permits = new Set(["on", "enabled", "allow", "ask"]);
  const rows = [
    { id: "found", label: "Found", help: "There is a {name} folder with a SKILL.md." },
    { id: "readable", label: "Readable", help: "The file is plain text with a name and description." },
    { id: "on", label: "Switched on", help: "Not turned off in Sneck." },
    { id: "settings", label: "Settings allow it", help: "The agent’s own settings don’t turn it off." },
    { id: "loaded", label: "Actually loaded", help: "The agent really picked it up." },
  ];
  const checkRows = [
    { id: "winner", label: "Which copy wins", help: "The copy {name} would use when folders clash." },
    { id: "name", label: "Name", help: "The folder and frontmatter name follow the skill name rule." },
    { id: "header", label: "Header", help: "The top of the file has a name, description and valid frontmatter." },
    { id: "paths", label: "File rule", help: "A paths rule limits when the agent offers this skill." },
    { id: "description", label: "Description", help: "The description says what the skill does and when to use it." },
    { id: "listing", label: "Listing budget", help: "Whether the agent’s skill list fits its budget." },
  ];
  const legend = [
    { state: "ok", word: "Checked and fine" }, { state: "fail", word: "Fails here" },
    { state: "unknown", word: "Unknown" }, { state: "skip", word: "Not checked yet" },
  ];
  const unknown = { state: "unknown", word: "Unknown" };
  const skipped = { state: "skip", word: "—" };
  const ok = (word) => ({ state: "ok", word });
  const fail = (word, path = "") => ({ state: "fail", word, path });
  const baseUnknownWords = {
    found: "whether it has a copy here",
    readable: "whether the skill file can be read",
    on: "whether it is switched on in Sneck",
    settings: "whether its settings allow it",
  };
  const checkUnknownWords = {
    winner: "which copy wins",
    name: "whether its name is allowed",
    header: "whether its header is valid",
    paths: "whether a file rule limits it",
    description: "whether its description says when to use it",
    listing: "whether the skill list fits its budget",
  };

  function joinUnknown(parts) {
    const list = parts.filter(Boolean);
    if (list.length < 2) return list.join("");
    return list.slice(0, -1).join(", ") + " and " + list[list.length - 1];
  }

  function placesIn(scopes) {
    return scopes.filter((scope) => scope.exists !== false && ["agent", "project"].includes(scope.kind));
  }

  function discoveryQuery(scope, project, name, listing = false) {
    if (!consumers.has(scope.consumer)) return "";
    const query = new URLSearchParams({ explain: scope.consumer, skill: name, listing: listing ? "1" : "0" });
    if (scope.kind === "project" && project) query.set("project", project);
    return `/api/doctor?${query}`;
  }

  function listingQuery(scope, project, name) {
    if (!listingConsumers.has(scope.consumer)) return "";
    const query = new URLSearchParams({ explain: scope.consumer, skill: name, listing: "1" });
    if (scope.kind === "project" && project) query.set("project", project);
    return `/api/doctor?${query}`;
  }

  function settingsCell(record, scope) {
    const state = record.native_state;
    const sources = state?.sources;
    // Native settings are observed in the server's startup context for the
    // user scope. A project place uses the explain settings check instead.
    if (scope.kind === "project" || state?.consumer !== scope.consumer || !Array.isArray(sources) || !sources.length) return unknown;
    if (sources.some((source) => !sourceStatuses.has(source?.status) || source.invalid_entries)) return unknown;
    const declarations = sources.filter((source) => source.status === "ok" && source.declared);
    if (declarations.some((source) => String(source.source).startsWith("project"))) return unknown;
    const denied = declarations.filter((source) => blocks.has(source.declared));
    const allowed = declarations.some((source) => permits.has(source.declared));
    if (scope.consumer === "opencode" && denied.length && allowed) return unknown;
    const observed = state.observed_setting;
    if (blocks.has(observed) || (!observed && denied.length)) {
      const source = denied.length === 1 ? denied[0].source : "";
      const path = scope.consumer === "claude-code" && source === "user" ? "~/.claude/settings.json" : "";
      return fail("Turned off", path);
    }
    if (denied.length && !permits.has(observed)) return unknown;
    return sources.some((source) => source.status === "ok" || source.status === "missing") ? ok("No block seen") : unknown;
  }

  function reportSettingsCheck(report) {
    if (!Array.isArray(report?.checks)) return null;
    const check = report.checks.find((item) => item && item.id === "settings");
    return check && typeof check.state === "string" && typeof check.word === "string" ? check : null;
  }

  function settingsCellFromCheck(check, scope) {
    const cell = { state: check.state, word: check.word };
    const place = check.evidence && check.evidence.place;
    if (check.state === "fail" && scope.kind !== "project" && typeof place === "string" && place.startsWith("~/")) {
      cell.path = place;
    }
    return cell;
  }

  function checkDetail(check) {
    return [check?.text, check?.fix].filter(Boolean).join(" ").trim();
  }

  function settingsHref(place, check, fallbackHref, fallbackLabel) {
    if (place.kind === "project" && /project skills/i.test(String(check?.fix || ""))) {
      const href = Jack.router?.toolHref ? Jack.router.toolHref("project-skills") : "#/advanced/project-skills";
      if (href) return { href, label: "Open Project skills" };
    }
    return { href: fallbackHref || "", label: fallbackHref ? (fallbackLabel || "Open skill page") : "" };
  }

  function copyChecks(record, scope, settingsCheck) {
    const observed = Domain.observeRecord(record);
    const found = record.document_missing ? fail("No skill file") : observed.linkEscape ? unknown : ok("Yes");
    let readable = unknown;
    if (!observed.linkEscape && !observed.notAddressable) {
      readable = observed.malformedDocument ? fail("Can’t read") : record.content_hash ? ok("Yes") : unknown;
    }
    const switched = observed.isDisabled ? fail("Off") : record.disabled === false || record.disabled === 0 ? ok("On") : unknown;
    const settings = settingsCheck ? settingsCellFromCheck(settingsCheck, scope) : settingsCell(record, scope);
    return [found, readable, switched, settings];
  }

  function mergedCell(copies, step) {
    const first = copies[0][step];
    if (copies.some((checks) => checks[step].state !== first.state || checks[step].word !== first.word)) return unknown;
    return copies.every((checks) => checks[step].path === first.path) ? first : { ...first, path: "" };
  }

  function doctorFound(report, name, scope) {
    // A reported name, a winner, or a redacted root alone does not identify a
    // particular tracked place. Accept only an observation of this exact root.
    if (report?.consumer !== scope.consumer || report.skill !== name || !scope.path) return false;
    return Array.isArray(report.tiers) && report.tiers.some((tier) => (tier.roots || []).includes(scope.path) &&
      [...(tier.instances || []), ...(tier.skipped || [])].some((copy) =>
        copy.name === name && copy.root === scope.path && typeof copy.path === "string" &&
        (copy.path.startsWith(scope.path + "/") || copy.path.startsWith(scope.path + "\\")) &&
        (!copy.scope || copy.scope === scope.id)));
  }

  function placeChecks(copies, scope, report, name, settingsCheck) {
    if (!copies.length) {
      const observed = scope.exists && scope.availability === "writable";
      const missing = observed && !doctorFound(report, name, scope);
      return [missing ? fail("No copy here") : unknown, skipped, skipped, skipped, missing ? skipped : unknown];
    }
    const checked = copies.map((copy) => copyChecks(copy, scope, settingsCheck));
    const checks = [];
    for (let step = 0; step < rows.length - 1; step++) {
      const previous = checks.at(-1)?.state;
      checks.push(previous === "fail" || previous === "skip" ? skipped : mergedCell(checked, step));
    }
    /* A copy that failed a step is not expected to load, so there is nothing left to ask. */
    return [...checks, checks.some((cell) => cell.state === "fail") ? skipped : unknown];
  }

  function samePath(left, right) {
    const clean = (value) => String(value || "").replace(/\\/g, "/").replace(/\/+$/, "");
    return clean(left) === clean(right);
  }

  function textMentionsPlace(text, scope) {
    const cleanPath = String(scope.path || "").replace(/\\/g, "/").replace(/\/+$/, "");
    if (!cleanPath) return false;
    for (const token of String(text || "").split(/[\s,;()]+/)) {
      const clean = token.replace(/^['"(]+|[)'".,:]+$/g, "");
      if (!clean) continue;
      if (clean.startsWith("~/")) {
        if (scope.kind === "project") continue;
        const tail = clean.slice(2);
        if (cleanPath === tail || cleanPath.endsWith("/" + tail)) return true;
      } else if (clean.startsWith("/")) {
        if (cleanPath === clean.replace(/\/+$/, "")) return true;
      } else if (scope.kind === "project") {
        if (cleanPath === clean || cleanPath.endsWith("/" + clean)) return true;
      }
    }
    return false;
  }

  function extraChecks(copies, scope, report, name, project, listingState) {
    const result = {};
    if (!copies.length) return result;
    const byId = new Map((Array.isArray(report?.checks) ? report.checks : []).map((check) => [check.id, check]));
    const copyPaths = copies.map((copy) => copy.physical_path || copy.path || "");
    for (const row of checkRows) {
      if (row.id === "listing") {
        if (!listingConsumers.has(scope.consumer)) continue;
        const check = byId.get("listing");
        if (check) {
          result.listing = check;
          continue;
        }
        const query = listingQuery(scope, project, name);
        const state = listingState?.[query];
        if (state === "error" || state === "done") {
          result.listing = { id: "listing", state: "unknown", word: "Unknown",
            text: "The listing budget couldn’t be checked.", fix: null, evidence: null };
        } else {
          result.listing = { id: "listing", state: "skip", word: "Checking…",
            text: "Checking the listing budget…", fix: null, evidence: null, pending: true };
        }
        continue;
      }
      const check = byId.get(row.id);
      if (!check) continue;
      if (row.id === "winner" && check.state === "ok" && check.word === "One copy wins" && check.evidence?.path) {
        const evidencePath = String(check.evidence.path);
        const knownPath = evidencePath && !evidencePath.startsWith("<");
        const wins = knownPath ? copyPaths.some((path) => samePath(path, evidencePath))
          : textMentionsPlace(check.text, scope);
        result.winner = wins ? { ...check, word: "This copy wins" } : {
          ...check, state: "fail", word: "Another copy wins",
          fix: "Open the skill page to compare copies and remove or move the one that should not win.",
        };
        continue;
      }
      result[row.id] = check;
    }
    return result;
  }

  function checkedPlaces(name, scopes, records, project, reports, listingState) {
    const byScope = new Map();
    for (const record of records) {
      if (record.name !== name) continue;
      if (!byScope.has(record.scope)) byScope.set(record.scope, []);
      byScope.get(record.scope).push(record);
    }
    return placesIn(scopes).map((scope) => {
      const base = window.SkillsV2Model.agentMark(scope.id, scope.label);
      const displayName = window.SkillsV2Model.placeName
        ? window.SkillsV2Model.placeName(scope.id, scope.label, scope.kind) : base.name;
      const agent = { ...base, name: displayName };
      const copies = byScope.get(scope.id) || [];
      const query = discoveryQuery(scope, project, name, false);
      const report = reports.get(query);
      const settings = reportSettingsCheck(report);
      const checks = placeChecks(copies, scope, report, name, settings);
      const appliedSettings = settings && checks[3] && checks[3].state !== "skip" &&
        checks[3].state === settings.state && checks[3].word === settings.word ? settings : null;
      return { ...agent, path: window.SkillsV2Model.homePath(scope.path || ""),
        consumer: scope.consumer, kind: scope.kind, hasCopies: copies.length > 0,
        checks, settingsCheck: appliedSettings,
        extra: extraChecks(copies, scope, report, name, project, listingState) };
    });
  }

  /* One answer for the skill. A project report also covers this computer's own folder,
     but the page may read only added projects; then the own-folder answer stands,
     unless the project holds a copy that could reach the cloud. */
  function cloudCheck(scopes, records, project, name, reports) {
    const claude = placesIn(scopes).filter((scope) => scope.consumer === "claude-code");
    const answer = (kind) => claude.filter((scope) => (scope.kind === "project") === (kind === "project"))
      .map((scope) => reports.get(discoveryQuery(scope, project, name, false)))
      .flatMap((report) => Array.isArray(report?.checks) ? report.checks : [])
      .find((check) => check?.id === "cloud") || null;
    const inProject = answer("project");
    if (inProject && inProject.word !== "Unknown") return inProject;
    const own = answer("own");
    const projectCopy = claude.some((scope) => scope.kind === "project" &&
      records.some((record) => record.name === name && record.scope === scope.id));
    if (own?.state === "ok" || !projectCopy) return own || (projectCopy ? inProject : null);
    return { id: "cloud", state: "unknown", word: "Can’t tell",
      text: "This project has its own copy, and Sneck checks only projects you have added.",
      fix: "Add this project folder on the Skills page, then check again." };
  }

  function sentencePlace(place, start = false) {
    const name = String(place && place.name || "");
    if ((place && place.id === "agents") || /^shared folder$/i.test(name)) return (start ? "The" : "the") + " shared folder";
    const project = name.match(/^This project(?: · (.+))?$/i);
    if (project) {
      const folder = project[1] || "";
      return (start ? "This" : "this") + " project’s" + (folder ? " " + folder + " folder" : " folder");
    }
    return name;
  }

  function lowerFirst(text) {
    const value = String(text || "");
    return value ? value.charAt(0).toLowerCase() + value.slice(1) : value;
  }

  function nextStep(places, name, href, editHref) {
    // A missing copy in another place does not explain a problem with a copy
    // that exists. Keep each place's first failing check, but show real copy
    // failures before optional availability in another place.
    const hasCopies = places.some((place) => place.hasCopies);
    for (const place of places) {
      if (hasCopies && place.checks[0].word === "No copy here") continue;
      const failed = place.checks.findIndex((cell) => cell.state === "fail");
      if (failed === -1) continue;
      const { path, word } = place.checks[failed];
      if (failed === 3 && place.settingsCheck) {
        const check = place.settingsCheck;
        const link = settingsHref(place, check, href, "Open skill page");
        return {
          title: sentencePlace(place, true) + "’s own settings turn this skill off",
          text: checkDetail(check), place, path: path || "",
          linkHref: link.href, linkLabel: link.label,
        };
      }
      if (/^Can.t read$/.test(word)) {
        const header = place.extra && place.extra.header;
        const text = header && header.state === "fail"
          ? [header.text, header.fix].filter(Boolean).join(" ")
          : "The file can’t be read as a skill document.";
        return { title: sentencePlace(place, true) + " can’t read this file", text,
          place, path: "", linkHref: href, linkLabel: "Open skill page" };
      }
      const suggestions = [
        { title: word === "No skill file" ? "The skill file is missing in " + sentencePlace(place) : "There’s no copy in " + sentencePlace(place),
          text: word === "No copy here" ? "This only matters if you want to use the skill in this place. Open the skill page to add a copy." : "Open the skill page to see where a copy is available, then add it to this place." },
        { title: sentencePlace(place, true) + " copy can’t be read", text: "Open the skill page to compare copies and see how to repair the file." },
        { title: "The file is switched off in " + sentencePlace(place), text: "Open the skill page and use the square for this place to turn it on." },
        { title: sentencePlace(place, true) + "’s own settings turn this skill off",
          text: `The file is fine and switched on, but ${sentencePlace(place)}’s own settings switch ${name} off. This page never changes agent settings files, so this one is yours to edit.` },
      ];
      return { ...suggestions[failed], place, path, linkHref: href, linkLabel: "Open skill page" };
    }
    // Conditions and hints never outrank a failure; only another failed check does.
    for (const place of places) {
      const failed = checkRows.find((row) => place.extra[row.id]?.state === "fail");
      if (!failed) continue;
      const check = place.extra[failed.id];
      if (failed.id === "winner") {
        const title = check.word === "Another copy wins" ? "Another copy wins for " + sentencePlace(place)
          : check.word + " in " + sentencePlace(place);
        return { title, text: `${check.text} ${check.fix || ""}`.trim(),
          place, path: "", linkHref: href, linkLabel: "Open skill page" };
      }
      if (failed.id === "header" || failed.id === "name") {
        const title = failed.id === "header" ? "The header needs repair in " + sentencePlace(place)
          : "The name may be refused in " + sentencePlace(place);
        return { title, text: check.text, place, path: "", linkHref: editHref, linkLabel: "Open editor" };
      }
      return { title: check.word + " in " + sentencePlace(place), text: check.text, place, path: "",
        linkHref: href, linkLabel: "Open skill page" };
    }
    return null;
  }

  function answerLine(place, href, editHref) {
    const existing = [
      { word: "No copy here", line: "No copy here", fix: "Only matters if you want to use the skill in this place.",
        href, linkLabel: "Add a copy", tone: "optional" },
      { word: "No skill file", line: "The skill file is missing", fix: "Open the skill page to see where a copy is available, then add it here.",
        href, linkLabel: "Open skill page", tone: "fail" },
      { word: "Can’t read", line: "The file can’t be read", fix: "Open the skill page to compare copies and see how to repair the file.",
        href, linkLabel: "Open skill page", tone: "fail" },
      { word: "Off", line: "Switched off in Sneck", fix: "Open the skill page and use the square for this place to turn it on.",
        href, linkLabel: "Open skill page", tone: "fail" },
      { word: "Turned off", line: "Switched off in its settings",
        fix: "The file is fine and switched on, but the agent’s own settings switch it off. This page never changes agent settings files, so this one is yours to edit.",
        href: "", linkLabel: "", tone: "fail" },
    ];
    const sentence = sentencePlace(place);
    const base = { id: place.id, name: place.name, sentence, mark: place.mark, initials: place.initials };
    const failed = existing.find((item) => place.checks.some((cell) => cell.state === "fail" &&
      (cell.word === item.word || (item.word === "Turned off" && /^Turned off\b/.test(cell.word)))));
    if (failed) {
      if (failed.word === "Turned off" && place.settingsCheck) {
        const check = place.settingsCheck;
        const link = settingsHref(place, check, "", "");
        return { ...base, ...failed, line: check.text || failed.line,
          fix: check.fix || check.text || "", href: link.href, linkLabel: link.label, tone: "fail" };
      }
      return { ...base, ...failed };
    }
    const extraFail = checkRows.map((row) => place.extra[row.id]).find((check) => check?.state === "fail");
    if (extraFail) {
      const editable = extraFail.id === "header" || extraFail.id === "name";
      return {
        ...base, line: extraFail.word, fix: extraFail.fix || extraFail.text,
        href: editable ? editHref : href, linkLabel: editable ? "Open editor" : "Open skill page", tone: "fail",
      };
    }
    let warning = checkRows.map((row) => place.extra[row.id])
      .find((check) => check?.state === "warn");
    const settingsIndex = rows.findIndex((row) => row.id === "settings");
    if (!warning && place.settingsCheck && place.checks[settingsIndex]?.state === "warn") {
      warning = place.settingsCheck;
    }
    let hint = null;
    if (warning) {
      const editable = warning.id === "description" || warning.id === "header" || warning.id === "name";
      const listingNote = warning.id === "listing" && /not listed|without description/i.test(warning.word || "");
      const hasFix = !!(warning.fix || warning.text);
      const line = listingNote ? "lists it by name only" + (hasFix ? "." : "") : lowerFirst(warning.word || "") + (hasFix ? "." : "");
      let fix = warning.fix || warning.text || "";
      if (listingNote && warning.fix) fix = `To show descriptions, ${lowerFirst(warning.fix).replace(/\.?$/, ".")}`;
      const hintLink = warning.id === "settings"
        ? settingsHref(place, warning, href, "Open skill page")
        : { href: editable ? editHref : href, label: editable ? "Open editor" : "Open skill page" };
      hint = { line, fix, href: hintLink.href, linkLabel: hintLink.label };
    }
    const unknownParts = [];
    rows.forEach((row, index) => {
      if (row.id === "loaded") return;
      const cell = place.checks && place.checks[index];
      if (cell?.state === "unknown" && baseUnknownWords[row.id]) unknownParts.push(baseUnknownWords[row.id]);
    });
    for (const row of checkRows) {
      if (place.extra?.[row.id]?.state === "unknown" && checkUnknownWords[row.id]) {
        unknownParts.push(checkUnknownWords[row.id]);
      }
    }
    const listingPending = !!place.extra?.listing?.pending;
    if (unknownParts.length || listingPending) {
      const line = unknownParts.length
        ? joinUnknown(unknownParts) + (listingPending ? ". Still checking the skill list…" : "")
        : "So far nothing found that stops it. Still checking the skill list…";
      const hintText = hint ? [hint.line, hint.fix].filter(Boolean).join(" ") : "";
      return {
        ...base, line, fix: hintText || null, href: hint?.href || "",
        linkLabel: hint?.linkLabel || "", tone: "unknown",
      };
    }
    if (hint) return { ...base, ...hint, tone: "warn" };
    const condition = checkRows.map((row) => place.extra[row.id])
      .find((check) => check?.state === "info" && check.id === "paths");
    return {
      ...base,
      line: "Nothing found that stops it", fix: condition ? condition.text : null,
      href: "", linkLabel: "", tone: "ok",
    };
  }

  Jack.register((app) => {
    app.component("jf-why-screen", {
      props: { name: String, scopes: Array, records: Array, project: String, busy: Boolean, error: String, readerHref: String },
      emits: ["refresh"],
      data: () => ({ rows, checkRows, legend, reports: new Map(), listingState: {}, generation: 0, checking: false,
        waitingForInventory: false, checked: false, discoveryError: false, copyStatus: "" }),
      computed: {
        observations() { return { name: this.name, scopes: this.scopes, records: this.records, project: this.project }; },
        places() { return checkedPlaces(this.name, this.scopes, this.records, this.project, this.reports, this.listingState); },
        cloud() { return this.error || this.pending ? null : cloudCheck(this.scopes, this.records, this.project, this.name, this.reports); },
        extraRows() {
          return checkRows.filter((row) => this.places.some((place) => place.extra?.[row.id]));
        },
        next() { return this.error ? null : nextStep(this.places, this.name, this.href, this.editHref); },
        answers() {
          if (this.error) return [];
          if (this.pending) {
            return this.places.map((place) => ({
              id: place.id, name: place.name, mark: place.mark, initials: place.initials,
              line: "Checking…", fix: null, href: "", linkLabel: "", tone: "unknown",
            }));
          }
          return this.places.map((place) => {
            if (this.discoveryError && consumers.has(place.consumer) && !place.extra?.winner) {
              return {
                id: place.id, name: place.name, mark: place.mark, initials: place.initials,
                line: "Some discovery checks couldn’t be completed for this place.",
                fix: null, href: "", linkLabel: "", tone: "unknown",
              };
            }
            const answer = answerLine(place, this.href, this.editHref);
            return { ...answer, sentence: answer.sentence || sentencePlace(place), label: sentencePlace(place, true) };
          });
        },
        href() { return this.readerHref || Jack.router.skillHref(this.name); },
        editHref() { return Jack.router.skillHref(this.name, "edit"); },
        listingPending() {
          return Object.values(this.listingState || {}).some((state) => state === "pending");
        },
        pending() { return this.busy || this.checking || this.waitingForInventory; },
        problemAnswers() { return this.answers.filter((answer) => answer.tone === "fail"); },
        noCopyAnswers() { return this.answers.filter((answer) => answer.tone === "optional"); },
        hintAnswers() { return this.answers.filter((answer) => answer.tone === "warn"); },
        fineAnswers() { return this.answers.filter((answer) => answer.tone === "ok"); },
        unknownAnswers() { return this.answers.filter((answer) => answer.tone === "unknown"); },
        checkedPlaces() { return this.places.filter((place) => place.hasCopies); },
        noCopyNames() {
          const names = this.noCopyAnswers.map((answer) => answer.sentence || answer.name);
          const kinds = new Map(this.places.map((place) => [place.id, place]));
          if (!this.places.some((place) => place.hasCopies && place.kind === "project")) return names;
          // Next to a project copy, a bare agent name reads as if that agent had no copy at all.
          const own = [], rest = [];
          this.noCopyAnswers.forEach((answer, index) => {
            const agent = kinds.get(answer.id)?.kind !== "project" && names[index] === answer.name;
            (agent ? own : rest).push(names[index]);
          });
          if (!own.length) return rest;
          return [...rest, own.length === 1 ? "your own " + own[0] + " folder"
            : "your own folders for " + this.joinNames(own)];
        },
        fineNames() { return this.fineAnswers.map((answer) => answer.sentence || answer.name); },
        problemCount() { return this.problemAnswers.length; },
        singleProblem() { return this.problemAnswers.length === 1 ? this.problemAnswers[0] : null; },
        status() {
          if (this.pending) return "Checking the skill folders…";
          if (this.listingPending) return "Checking the listing budget…";
          if (this.error) return "The skill folders couldn’t be read again.";
          if (this.discoveryError) return "Some discovery checks couldn’t be completed.";
          if (this.checked && this.places.length) return "Checked just now.";
          return "";
        },
      },
      watch: {
        observations(next, previous) {
          if (next.records !== previous.records) this.waitingForInventory = false;
          this.checkDiscovery();
        },
        busy(value) {
          if (!value) this.waitingForInventory = false;
        },
      },
      mounted() {
        this.$refs.heading?.focus({ preventScroll: true });
        this.checkDiscovery();
      },
      beforeUnmount() { this.generation++; },
      methods: {
        checkAgain() {
          if (this.pending) return;
          this.waitingForInventory = true;
          this.copyStatus = "";
          this.listingState = {};
          this.$emit("refresh");
        },
        async checkDiscovery() {
          const generation = ++this.generation;
          const queries = new Set(placesIn(this.scopes).map((scope) => discoveryQuery(scope, this.project, this.name, false)).filter(Boolean));
          this.checking = true;
          this.checked = false;
          this.copyStatus = "";
          this.listingState = {};
          const results = await Promise.allSettled([...queries].map(async (query) => [query, (await Domain.api(query)).explain]));
          if (generation !== this.generation) return;
          const reports = new Map(results.filter((result) => result.status === "fulfilled").map((result) => result.value));
          this.reports = reports;
          this.discoveryError = results.some((result) => result.status === "rejected" || !result.value[1] ||
            ["unknown-consumer", "missing-project"].includes(result.value[1].resolution));
          this.checking = false;
          this.checked = true;
          return this.loadListing(generation);
        },
        async loadListing(generation) {
          if (generation !== this.generation) return;
          const seen = new Set();
          const pairs = [];
          for (const scope of placesIn(this.scopes)) {
            if (!listingConsumers.has(scope.consumer)) continue;
            const listing = listingQuery(scope, this.project, this.name);
            if (!listing || seen.has(listing)) continue;
            seen.add(listing);
            pairs.push({ listing, base: discoveryQuery(scope, this.project, this.name, false) });
          }
          if (!pairs.length) return;
          const pending = {};
          for (const pair of pairs) pending[pair.listing] = "pending";
          this.listingState = pending;
          const results = await Promise.allSettled(pairs.map(async (pair) => ({
            ...pair, report: (await Domain.api(pair.listing)).explain,
          })));
          if (generation !== this.generation) return;
          const reports = new Map(this.reports);
          const state = { ...this.listingState };
          for (const [index, result] of results.entries()) {
            if (result.status !== "fulfilled" || !result.value?.report) {
              const pair = pairs[index];
              if (pair) state[pair.listing] = "error";
              continue;
            }
            const { listing, base, report } = result.value;
            const existing = reports.get(base);
            if (existing) {
              const checks = [
                ...(existing.checks || []).filter((check) => check.id !== "listing"),
                ...((report.checks || []).filter((check) => check.id === "listing")),
              ];
              reports.set(base, { ...existing, checks });
            }
            state[listing] = "done";
          }
          this.reports = reports;
          this.listingState = state;
        },
        joinNames(names) {
          const list = (names || []).map(String);
          if (list.length < 2) return list.join("");
          return list.slice(0, -1).join(", ") + " and " + list[list.length - 1];
        },
        evidenceText(evidence) {
          if (!evidence || !evidence.place) return "";
          const line = evidence.line == null ? "" : ":" + evidence.line;
          return window.SkillsV2Model.homePath(evidence.place) + line;
        },
        evidenceSource(evidence) { return (evidence && evidence.source_url) || ""; },
        placeEntries(place) {
          const entries = [];
          rows.forEach((row, index) => {
            const cell = place.checks && place.checks[index];
            if (!cell) return;
            const check = row.id === "settings" && place.settingsCheck && cell.state !== "skip" ? place.settingsCheck : null;
            entries.push({ key: "base:" + row.id, id: row.id, label: row.label,
              state: cell.word === "No copy here" ? "optional" : cell.state,
              word: cell.word, text: check ? check.text || "" : "", fix: check ? check.fix || "" : "",
              path: check ? "" : (cell.path || ""), evidence: check ? check.evidence || null : null,
              fromCheck: !!check });
          });
          for (const row of checkRows) {
            const check = place.extra && place.extra[row.id];
            if (!check) continue;
            entries.push({ key: "extra:" + row.id, id: row.id, label: row.label,
              state: check.pending ? "skip" : check.state, word: check.word,
              text: check.text || "", fix: check.fix || "", path: "", evidence: check.evidence || null,
              pending: !!check.pending });
          }
          return entries;
        },
        placeIssues(place) {
          const rank = (entry) => {
            if (entry.word === "No copy here") return 5;
            if (entry.pending || /^Checking/.test(entry.word || "")) return 4;
            if (entry.state === "fail") return 0;
            if (entry.state === "unknown") return 1;
            if (entry.state === "warn") return 2;
            return 3;
          };
          return this.placeEntries(place).filter((entry) =>
            entry.state === "fail" || entry.state === "warn" || entry.state === "unknown" || entry.state === "info" ||
            entry.pending || /^Checking/.test(entry.word || "") ||
            (entry.fromCheck && entry.state === "ok"))
            .sort((a, b) => rank(a) - rank(b));
        },
        placeFineCount(place) {
          return this.placeEntries(place).filter((entry) => entry.state === "ok").length;
        },
        placeSkippedCount(place) {
          return this.placeEntries(place).filter((entry) =>
            entry.state === "skip" && !entry.pending && !/^Checking/.test(entry.word || "") && entry.word !== "No copy here").length;
        },
        placeSummary(place) {
          const issues = this.placeIssues(place);
          const real = issues.filter((entry) => entry.word !== "No copy here" && entry.id !== "loaded" && entry.state !== "ok");
          if (real.length) {
            const first = real[0];
            return first.label + ": " + first.word + (real.length > 1 ? " · " + (real.length - 1) + " more" : "");
          }
          if (issues.some((entry) => entry.word === "No copy here")) return "No copy here";
          const fine = this.placeFineCount(place);
          if (fine) return fine + (fine === 1 ? " check is fine" : " checks are fine");
          return "Not checked";
        },
        /* Shortened for reading; the copy button still copies the whole path. */
        shown(path) {
          const text = String(path || "");
          return text.includes("<redacted>") ? "Unknown" : window.SkillsV2Model.homePath(text);
        },
        async copySettingsPath() {
          const path = this.next?.path;
          if (!path || this.pending) return;
          const generation = this.generation;
          try {
            await navigator.clipboard.writeText(path);
            if (generation === this.generation) this.copyStatus = "Settings path copied.";
          } catch {
            if (generation === this.generation) this.copyStatus = "Select the settings path above to copy it.";
          }
        },
      },
      template: `<div class="jf-why-screen">
        <header class="jf-why-heading">
          <nav class="jf-why-breadcrumb" aria-label="Breadcrumb">
            <a href="#/skills">Skills</a><span aria-hidden="true">/</span>
            <a :href="href" translate="no">{{ name }}</a><span aria-hidden="true">/</span>
            <span aria-current="page">Why isn’t it running?</span>
          </nav>
          <h1 id="h1" ref="heading" tabindex="-1">Why isn’t {{ name }} running?</h1>
          <p>We check each place from top to bottom. Fix what comes first, then check again.</p>
        </header>

        <section v-if="next" class="jf-why-next" aria-labelledby="jf-why-next-title">
          <span class="jf-agent-mark sm-ag" :data-a="next.place.mark" aria-hidden="true">{{ next.place.initials }}</span>
          <div class="jf-why-next-copy">
            <h2 id="jf-why-next-title">{{ problemCount > 1 ? problemCount + ' places need a fix' : next.title }}</h2>
            <p v-if="problemCount > 1">Each place below has one action for its fix.</p>
            <p v-else>{{ next.text }}</p>
            <code v-if="next.path" class="sm-mono" translate="no">{{ shown(next.path) }}</code>
            <p v-if="copyStatus" role="status">{{ copyStatus }}</p>
          </div>
          <div class="jf-why-actions">
            <button v-if="next.path" type="button" class="sm-btn sm-btn--accent" :disabled="pending" @click="copySettingsPath">Copy settings path</button>
            <a v-else-if="next.linkHref && problemCount <= 1" :href="next.linkHref" class="sm-btn sm-btn--accent">{{ next.linkLabel || 'Open skill page' }}</a>
            <button type="button" class="sm-btn" :disabled="pending" @click="checkAgain"><ic name="refresh"></ic>Check again</button>
          </div>
        </section>
        <div v-else-if="pending" class="jf-why-no-failure">
          <p>Checking the skill folders…</p>
          <button type="button" class="sm-btn" :disabled="pending" @click="checkAgain"><ic name="refresh"></ic>Check again</button>
        </div>
        <div v-else class="jf-why-no-failure">
          <p>{{ error ? 'The latest results are unavailable.' : listingPending ? 'So far nothing found that stops it. Still checking the skill list…' : places.length ? 'We found no failed checks in the copies we could read. Missing copies matter only if you want to use the skill in those places.' : 'There are no tracked places to check.' }}</p>
          <a v-if="!error && noCopyNames.length" :href="href" class="sm-btn">Open skill page</a>
          <button type="button" class="sm-btn" :disabled="pending" @click="checkAgain"><ic name="refresh"></ic>Check again</button>
        </div>

        <section v-if="problemAnswers.length > 1" class="jf-why-problems" aria-labelledby="jf-why-problems-title">
          <h2 id="jf-why-problems-title">What to fix</h2>
          <ul class="jf-why-problem-list">
            <li v-for="answer in problemAnswers" :key="answer.id" class="jf-why-problem">
              <span class="jf-agent-mark sm-ag" :data-a="answer.mark" aria-hidden="true">{{ answer.initials }}</span>
              <div class="jf-why-problem-copy">
                <p><strong>{{ answer.label || answer.name }}:</strong> {{ answer.line }}</p>
                <p v-if="answer.fix" class="jf-why-problem-fix">{{ answer.fix }}</p>
                <a v-if="answer.href" :href="answer.href" class="jf-why-problem-link">{{ answer.linkLabel }}</a>
              </div>
            </li>
          </ul>
        </section>

        <p v-if="noCopyNames.length" class="jf-why-missing">
          No copy in {{ joinNames(noCopyNames) }}. <a :href="href">Add a copy</a>
        </p>

        <section v-if="hintAnswers.length" class="jf-why-hints" aria-labelledby="jf-why-hints-title">
          <h2 id="jf-why-hints-title">Nothing stops it, but</h2>
          <ul>
            <li v-for="answer in hintAnswers" :key="answer.id">
              <strong>{{ answer.label || answer.name }}</strong> {{ answer.line }}<span v-if="answer.fix" class="jf-why-hint-fix">{{ answer.fix }}</span>
            </li>
          </ul>
        </section>

        <p v-if="fineNames.length" class="jf-why-fine"><strong>Sneck found nothing that stops it in</strong> {{ joinNames(fineNames) }}.</p>

        <section v-if="cloud" class="jf-why-cloud" aria-labelledby="jf-why-cloud-title">
          <h2 id="jf-why-cloud-title">In Claude’s cloud sessions</h2>
          <p><strong>{{ cloud.word }}.</strong> {{ cloud.text }}</p>
          <p v-if="cloud.fix" class="jf-why-check-fix">{{ cloud.fix }}</p>
        </section>

        <section v-if="unknownAnswers.length" class="jf-why-unknowns" aria-labelledby="jf-why-unknowns-title">
          <h2 id="jf-why-unknowns-title">Couldn’t check</h2>
          <ul>
            <li v-for="answer in unknownAnswers" :key="answer.id">
              <strong>{{ answer.label || answer.name }}:</strong> {{ answer.line }}<span v-if="answer.fix"> — {{ answer.fix }}</span>
            </li>
          </ul>
        </section>

        <section v-if="checkedPlaces.length" class="jf-why-checks" role="region" aria-labelledby="jf-why-checks-title">
          <h2 id="jf-why-checks-title">Checks in each place</h2>
          <div class="jf-why-grid" :aria-busy="pending">
            <details v-for="place in checkedPlaces" :key="place.id" class="jf-why-place-detail" :open="checkedPlaces.length === 1">
              <summary>
                <jf-agent :agent="place"></jf-agent>
                <span class="jf-why-place-summary">{{ placeSummary(place) }}</span>
              </summary>
              <div class="jf-why-place-body">
                <ul v-if="placeIssues(place).length" class="jf-why-check-list">
                  <li v-for="entry in placeIssues(place)" :key="entry.key" :class="['jf-why-check', 'is-' + entry.state]">
                    <div class="jf-why-check-head">
                      <span class="jf-why-check-label">{{ entry.label }}</span>
                      <span :class="['sm-chk', 'is-' + (entry.state === 'skip' ? 'unknown' : entry.state)]">
                        <span class="sm-chk__ic" aria-hidden="true">{{ entry.state === 'unknown' ? '?' : '' }}</span>
                        {{ entry.word }}
                      </span>
                    </div>
                    <p v-if="entry.text" class="jf-why-check-text">{{ entry.text }}</p>
                    <p v-if="entry.fix" class="jf-why-check-fix">{{ entry.fix }}</p>
                    <p v-if="entry.path" class="jf-why-check-path"><code translate="no">{{ shown(entry.path) }}</code></p>
                    <p v-if="evidenceText(entry.evidence)" class="jf-why-evidence">
                      <code translate="no">{{ evidenceText(entry.evidence) }}</code>
                      <a v-if="evidenceSource(entry.evidence)" :href="evidenceSource(entry.evidence)" target="_blank" rel="noopener" :aria-label="'Source for ' + entry.label">Source</a>
                    </p>
                  </li>
                </ul>
                <p v-if="placeFineCount(place)" class="jf-why-place-fine">{{ placeFineCount(place) }} {{ placeFineCount(place) === 1 ? 'check is' : 'checks are' }} fine.</p>
                <p v-if="placeSkippedCount(place)" class="jf-why-place-fine">{{ placeSkippedCount(place) }} not checked after an earlier step.</p>
              </div>
            </details>
          </div>
        </section>

        <p class="jf-why-loaded-note">Sneck can’t see which skills an agent really loaded. Ask the agent, for example: “Which skills can you use right now?”</p>
        <p class="jf-why-status sm-hint" role="status">{{ status }}</p>
      </div>`,
    });
  });
})();
