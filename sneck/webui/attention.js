/* Needs attention: review and fix differing or unreadable copies. */
"use strict";

(function () {
const Model = window.SkillsV2Model;
const Jack = window.Sneck;
const Router = Jack.router;
const { join, stripFrontmatter } = Model;
const { api } = window.SkillManagerDomain;
const { tableKey, columnScopes, oneColumnCopy, tableWritable, tableSource, copyFileState, replacementEffect, tableChoice } = Jack.table;

// Words the text-match heuristic counts that tell a reader nothing about why two skills look alike.
const FILLER_WORDS = new Set(["an", "and", "for", "from", "in", "of", "on", "or", "that", "the", "this", "to", "use", "when", "with"]);
const meaningful = (word) => !FILLER_WORDS.has(word);
/* Medians of the request below at 200/500/1,000/2,000 synthetic skills were 73/186/352/735 ms (2 rounds of
 * 5 warm reads, 2026-12-23); the first read at 1,000 took about 0.9 s. */
const READER_HINTS_AUTO_MAX_SKILLS = 1000;
const LOOK_BADGES = { overlap: { status: "linked", label: "May overlap" }, budget: { status: "different", label: "Over budget" },
  code: { status: "different", label: "Hidden code" }, "code-failed": { status: "different", label: "Not checked" },
  unseen: { status: "missing", label: "Not seen" }, lines: { status: "different", label: "Out of date" },
  "lines-failed": { status: "different", label: "Not checked" } };
const MAX_LISTED = 50;

function attentionTitle(item) {
  if (item.type === "split") return item.name + " has two versions, evenly split";
  if (item.type === "unreadable") return item.agent.name + " can’t read its copy of " + item.name;
  return item.agent.name + " has a different copy of " + item.name;
}

function attentionOption(id, label, fixLabel, source, targets, holders = []) {
  return { id, label, fixLabel, source, targets, holders };
}

Jack.feature({
  watch: {
    attentionReadKey() { if (this.route.page === "inbox") this.ensureBodies(this.attentionReads); },
    attentionHintKey() { this.loadAttentionHints(); this.loadInstalledCode(); this.loadProjectLines(); },
    readerHintsAutoKey() { if (this.readerHintsAutoKey) this.checkReaderSimilar(); },
  },
  data() {
    return { attentionSkipped: [], attentionFixed: [], attentionChoice: null, attentionCompare: "", attentionError: "",
      attentionHints: null, attentionHintsError: false, attentionHintsKey: "", attentionHintsLoadingKey: "", attentionHintsGen: 0,
      installedCode: null, installedCodeError: false, installedCodeGen: 0,
      projectLines: null, projectLinesError: false, projectLinesGen: 0 };
  },
  computed: {
    attentionItems() {
      return [...this.tableProblems].sort((a, b) => Number(b.type === "unreadable") - Number(a.type === "unreadable"));
    },
    attentionToFix() {
      const skipped = new Set(this.attentionSkipped);
      return this.attentionItems.filter((item) => !skipped.has(item.id));
    },
    /* Things worth a look rather than fixing, found on this computer with no AI: pairs of skills whose
     * names and descriptions read alike, and Claude Code's skill list running past its estimated budget.
     * Only the explicit Needs attention page loads this on arrival; a reader asks for it on request. */
    attentionHintKey() {
      return this.route.page === "inbox" && this.checkedAt ? String(this.checkedAt) : "";
    },
    /* The data version whose hygiene hints the current screen can show. */
    attentionHintsWantedKey() {
      const wanted = this.route.page === "inbox" || (this.route.page === "skill" && !this.route.screen);
      return wanted && this.checkedAt ? String(this.checkedAt) : "";
    },
    readerHintKey() {
      return this.route.page === "skill" && !this.route.screen && this.checkedAt ? String(this.checkedAt) : "";
    },
    readerHintsLarge() {
      return (this.shelfSkills?.length || 0) > READER_HINTS_AUTO_MAX_SKILLS;
    },
    /* Small libraries check on arrival; large ones leave the same check to the button. */
    readerHintsAutoKey() {
      return this.readerHintKey && !this.readerHintsLarge ? this.readerHintKey : "";
    },
    /* Hints belong to one library read; a refresh or another screen never shows a stale report. */
    readerHintReport() {
      const key = this.readerHintKey;
      return key && this.attentionHintsKey === key ? this.attentionHints : null;
    },
    readerHintsLoading() {
      return !!this.readerHintKey && this.attentionHintsLoadingKey === this.readerHintKey;
    },
    readerHintsError() {
      const key = this.readerHintKey;
      return !!key && this.attentionHintsKey === key && this.attentionHintsError;
    },
    /* Other skills whose text reads like the one on the page, from the same report. */
    readerSimilar() {
      const report = this.readerHintReport;
      if (!report) return null;
      const name = this.route.name, found = new Map();
      for (const finding of report.findings || []) {
        const pair = finding.instances || [];
        if (finding.category !== "near-duplicate" || pair.length !== 2 || !pair.some((x) => x.name === name)) continue;
        const other = pair.find((x) => x.name !== name);
        const match = Math.round((Number(finding.evidence?.similarity) || 0) * 100);
        if (!other || found.get(other.name)?.match >= match) continue;
        const shared = (finding.evidence?.shared_description_tokens || []).map(String).filter(meaningful).slice(0, 5);
        found.set(other.name, { name: other.name, match, href: Router.skillHref(other.name),
          why: `${match}% text match` + (shared.length ? `; descriptions share ${shared.join(", ")}` : "") });
      }
      return { rows: [...found.values()].sort((a, b) => b.match - a.match),
        partial: (report.degraded || []).some((x) => x.section === "near-duplicate") };
    },
    attentionLooks() {
      const looks = [...this.installedCodeLooks, ...this.claudeUnseenLooks, ...this.projectLineLooks], report = this.attentionHints;
      if (!report) return looks;
      for (const finding of report.findings || []) {
        if (finding.category !== "near-duplicate" || (finding.instances || []).length !== 2) continue;
        const [a, b] = finding.instances;
        looks.push({ id: "look:" + finding.id, look: true, kind: "overlap", name: a.name + " and " + b.name, finding });
      }
      const listing = report.claude_listing;
      if (listing && Number(listing.instances_observed) > 0 && listing.status === "over_budget_estimate") {
        looks.push({ id: "look:listing-budget", look: true, kind: "budget", name: "Claude Code’s skill list", listing });
      }
      return looks;
    },
    /* A check that did not finish is listed too, so silence never reads as "nothing found". */
    installedCodeLooks() {
      if (this.installedCodeError) return [{ id: "look:installed-code", look: true, kind: "code-failed", name: "Installed skills" }];
      return (this.installedCode?.findings || [])
        .filter((finding) => finding.category === "installed-hidden-code" && finding.instances?.length)
        .map((finding) => ({ id: "look:" + finding.id, look: true, kind: "code", name: finding.instances[0].name, finding }));
    },
    /* Claude Code reads its own folders, not the shared one (anthropics/claude-code#31005). */
    claudeUnseen() {
      const claude = this.tableColumns.find((column) => column.id === "claude-code");
      if (!claude) return [];
      return this.shelfSkills.flatMap((row) => {
        const shared = row.squareCopies.filter((copy) => copy.scope === "agents");
        if (shared.length !== 1 || !["on", "link"].includes(shared[0].state) || Model.squareStatus(row, claude) !== "missing") return [];
        return [{ name: row.name, source: shared[0], href: Router.skillHref(row.name), canCopy: !!claude.writable && !!tableSource(shared[0]) }];
      });
    },
    claudeUnseenLooks() {
      const count = this.claudeUnseen.length;
      return count ? [{ id: "look:claude-unseen", look: true, kind: "unseen", name: this.plural(count, "skill") + " Claude Code can’t see" }] : [];
    },
    projectLineLooks() {
      const projects = this.projectLines || [], failed = projects.filter((project) => project.not_checked);
      const looks = projects.filter((project) => project.lines.length)
        .map((project) => ({ id: "look:lines:" + project.folder, look: true, kind: "lines", name: project.name + "’s instructions", project }));
      if (this.projectLinesError || failed.length) looks.push({ id: "look:lines-failed", look: true, kind: "lines-failed", name: "Project instructions", failed });
      return looks;
    },
    /* A possible hidden script is not a hint: until it is skipped the page must not say all clear. */
    attentionReviews() { return this.installedCodeLooks.filter((item) => !this.attentionSkipped.includes(item.id)); },
    attentionLooksShown() { return this.attentionLooks.filter((item) => !this.attentionSkipped.includes(item.id)); },
    attentionGroups() {
      const skippedIds = new Set(this.attentionSkipped);
      const skipped = [...this.attentionItems, ...this.installedCodeLooks].filter((item) => skippedIds.has(item.id));
      const active = new Set(this.tableProblems.map((item) => item.id));
      const fixed = this.attentionFixed.filter((item) => !active.has(item.id));
      return [["To fix", this.attentionToFix], ["Worth a look", this.attentionLooksShown], ["Skipped", skipped], ["Fixed", fixed]]
        .filter(([title, items]) => items.length || (title === "To fix" && skipped.length))
        .map(([title, items]) => ({ id: title, title: title + " · " + items.length, items: items.map((item) => item.look
          ? { id: item.id, name: item.name, ...LOOK_BADGES[item.kind] }
          : {
            id: item.id, name: item.name, agent: item.agent && { ...item.agent, path: "" },
            status: title === "Fixed" ? "on" : item.type === "split" ? "version-1" : item.type,
            label: title === "Fixed" ? "Fixed" : item.type === "split" ? "Two versions" : "",
          }) }));
    },
    attentionItem() {
      const id = this.route.item;
      const live = this.tableProblems.find((item) => item.id === id);
      if (live) return live;
      const look = this.attentionLooks.find((item) => item.id === id);
      if (look) return look;
      const historic = this.attentionFixed.find((item) => item.id === id);
      if (historic) return historic;
      const legacy = /^(warn|bad):(.+)$/.exec(id || "");
      if (legacy) {
        const item = this.tableProblems.find((item) => item.name === legacy[2] &&
          (legacy[1] === "bad" ? item.type === "unreadable" : item.type !== "unreadable"));
        if (item) return item;
      }
      return this.attentionToFix[0] || this.attentionReviews[0] || this.attentionItems[0] || null;
    },
    attentionItemIsFixed() {
      return !!this.attentionItem && this.attentionFixed.some(({ id }) => id === this.attentionItem.id) &&
        !this.tableProblems.some((item) => item.id === this.attentionItem.id);
    },
    attentionOptions() {
      const item = this.attentionItem;
      if (!item || item.look || this.attentionItemIsFixed) return [];
      const usable = (option) => tableSource(option.source) && this.canReplaceTableCopies(option.targets);
      const groups = Model.squareCamps(item.row, this.tableColumns);
      if (item.type === "split") {
        return groups.map((group, index) => {
          const version = "Version " + (index + 1);
          return attentionOption(String(index + 1), version, "Keep " + version.toLowerCase(),
            group.find(tableSource), groups.filter((other) => other !== group).flat(), group);
        }).filter(usable);
      }
      const { copy, source, writable } = tableChoice(item.row, item.agent, this.tableColumns);
      if (!writable || !tableWritable(copy) || copy.record.decode_error) return [];
      if (item.type === "unreadable") {
        return [attentionOption("readable", "", "Replace with the readable copy", source, [copy])].filter(usable);
      }
      const name = item.agent.name;
      const others = groups.flat().filter((other) => other.hash !== copy.hash);
      /* Each card says where its version is now, as the split cards do. */
      return [
        attentionOption("shared", "The shared version", "Use the shared version in " + name, source, [copy], others),
        attentionOption("current", name + "’s version", "Use " + name + "’s version everywhere", copy, others, [copy]),
      ].filter(usable);
    },
    attentionOption() {
      const item = this.attentionItem;
      if (item?.type === "unreadable") return this.attentionOptions[0];
      const chosen = this.attentionChoice;
      if (!chosen || chosen.issue !== item?.id) return null;
      return this.attentionOptions.find((option) => this.attentionOptionKey(option) === chosen.key) || null;
    },
    attentionPair() {
      const option = this.attentionOption;
      if (!option || this.attentionItem.type === "unreadable") return null;
      const target = option.targets.find((copy) => copy.scope === this.attentionCompare) || option.targets[0];
      return [target, option.source];
    },
    attentionReads() {
      const sources = this.attentionOptions.map((option) => option.source);
      return this.attentionPair ? [...sources, this.attentionPair[0]] : sources;
    },
    attentionReadKey() {
      if (this.route.page !== "inbox") return "";
      return JSON.stringify([this.checkedAt, this.attentionReads.map((copy) => this.bodyKey(copy))]);
    },
    attentionChecked() {
      return this.checkedAt ? { skills: this.shelfSkills.length, places: this.tableColumns.length, at: this.checkedAt } : null;
    },
    attentionDetail() {
      const item = this.attentionItem;
      if (!item) return null;
      if (item.look) return this.attentionLookDetail(item);
      const fixed = this.attentionItemIsFixed;
      const option = this.attentionOption;
      const copy = item.agent && oneColumnCopy(item.row, item.agent);
      const agent = item.agent && { ...item.agent, path: "" };
      const allRead = this.attentionOptions.length > 1 && this.attentionOptions.every(({ source }) => this.bodyReady(source));
      const excerpts = allRead ? Model.differingExcerpts(this.attentionOptions.map(({ source }) => this.bodyOf(source))) : [];
      const options = this.attentionOptions.map(({ id, label, source, targets, holders }, index) => ({
        id, label,
        sub: (holders.length ? "Now in " + join(holders.map((holder) => holder.label)) + ". " : "") + "Copies to replace in " + join(targets.map((target) => target.label)) + ".",
        snippet: allRead ? excerpts[index]
          : this.bodyReady(source) ? stripFrontmatter(this.bodyOf(source)).trim().split("\n").slice(0, 3).join("\n") : "",
      }));
      const sameText = allRead && excerpts.every((text) => !text);
      const comparisons = this.attentionPair ? this.comparisonEvidence(this.attentionPair) : null;
      const canFix = !!option && (this.attentionPair || [option.source]).every((copy) => this.bodyReady(copy));
      const targets = (option?.targets || []).map((target) => ({ label: target.label, path: target.path }));
      const what = option ? "The replacement comes from " + option.source.label + ". The current folders go to Trash. The replacement includes the supporting files." +
        replacementEffect(option.source, option.targets) : "Choose the version to keep. Sneck moves the replaced folders to Trash.";
      const manual = fixed || options.length ? "" : copy?.record.decode_error
        ? "This file cannot be read as text. Open the skill for instructions to repair the file."
        : "Sneck can’t safely identify the folders to replace. Open the skill to check the copies.";
      return { id: item.id, title: attentionTitle(item), status: fixed ? "on" : item.type,
        label: fixed ? "Fixed" : item.type === "split" ? "Two versions" : undefined,
        line: fixed ? "Sneck checked the new copies." : this.attentionLine(item),
        agent, options: item.type === "unreadable" ? [] : options, sameText,
        selectedOption: option?.id, fixLabel: option?.fixLabel || "Choose a version first", what: manual || fixed ? "" : what,
        skillHref: Router.skillHref(item.name), fixed, skipped: this.attentionSkipped.includes(item.id),
        canFix, needsChoice: item.type !== "unreadable" && !option, manual, targets,
        readError: item.type === "unreadable" && option ? this.bodyErrorOf(option.source) : "",
        reading: item.type === "unreadable" && !!option && !this.bodyReady(option.source),
        comparePairs: this.attentionPair ? targets.map(({ label }, index) => ({ id: option.targets[index].scope, label })) : [],
        compareTarget: this.attentionPair?.[0].scope, comparisonEvidence: comparisons,
      };
    },
  },
  methods: {
    async loadAttentionHints(key = this.attentionHintKey) {
      if (!key) return;
      const gen = ++this.attentionHintsGen;
      this.attentionHintsLoadingKey = key;
      if (this.attentionHintsKey === key) this.attentionHintsError = false;
      try {
        const envelope = await api("/api/doctor?scope=all&hygiene=1&hints=1");
        if (gen !== this.attentionHintsGen || key !== this.attentionHintsWantedKey) return;
        this.attentionHints = envelope.hygiene || null;
        this.attentionHintsError = !this.attentionHints;
        this.attentionHintsKey = key;
      } catch (error) {
        /* The hints are extras: without them the list shows only what needs fixing. */
        if (gen !== this.attentionHintsGen || key !== this.attentionHintsWantedKey) return;
        this.attentionHints = null;
        this.attentionHintsError = true;
        this.attentionHintsKey = key;
      } finally {
        if (gen === this.attentionHintsGen && this.attentionHintsLoadingKey === key) this.attentionHintsLoadingKey = "";
      }
    },
    /* Reads the scripts inside installed skills, so it is slower than the hints and never delays them. */
    async loadInstalledCode() {
      const gen = ++this.installedCodeGen;
      if (!this.attentionHintKey) return;
      let report = null;
      try {
        report = (await api("/api/doctor?scope=all&hygiene=1&code=1")).hygiene || null;
      } catch (error) { /* Shown as "Not checked". */ }
      if (gen !== this.installedCodeGen) return;
      this.installedCode = report;
      this.installedCodeError = !report?.installed_code;
    },
    /* Reads the instruction files of tracked projects; no model is used. */
    async loadProjectLines() {
      const gen = ++this.projectLinesGen;
      if (!this.attentionHintKey) return;
      let projects = null;
      try {
        projects = (await api("/api/doctor?scope=all&hygiene=1&lines=1")).hygiene?.projects || null;
      } catch (error) { /* Shown as "Not checked". */ }
      if (gen !== this.projectLinesGen) return;
      this.projectLines = projects;
      this.projectLinesError = !projects;
    },
    attentionCopyForClaude(names) {
      const chosen = this.claudeUnseen.filter((skill) => skill.canCopy && names.includes(skill.name));
      if (!chosen.length || chosen.length > Model.BATCH_LIMIT || this.busy || this.loading || this.loadError) return;
      this.attentionError = "";
      return this.change("copy", { sources: chosen.map(({ source }) => source), scopes: ["claude-code"], originals: [],
        keys: chosen.map(({ name }) => tableKey(name, "claude-code")), failureTitle: "Couldn’t copy for Claude Code",
        message: (chosen.length === 1 ? chosen[0].name : chosen.length + " skills") + " copied for Claude Code.",
        /* The pressed button is gone once its skill is copied. */
        onVerified: () => { this.$nextTick(() => document.getElementById("attention-detail-heading")?.focus()); },
        onError: (failure) => {
          if (this.route.page !== "inbox") return false;
          this.attentionError = failure;
          return true;
        } });
    },
    /* The reader's Similar skills card calls this when the user asks; the explicit Needs
     * attention page still loads on arrival. A report already read for this library version
     * is reused, and a request in flight is shared rather than sent twice. */
    checkReaderSimilar() {
      const key = this.readerHintKey;
      if (!key || this.attentionHintsLoadingKey === key) return;
      if (this.attentionHintsKey === key && this.attentionHints && !this.attentionHintsError) return;
      return this.loadAttentionHints(key);
    },
    /* The free evidence for one "worth a look" item, and the AI step that goes with it. */
    attentionLookDetail(item) {
      const list = (values) => (Array.isArray(values) ? values.map(String).slice(0, 8) : []);
      const base = { id: item.id, status: LOOK_BADGES[item.kind].status, fixed: false, options: [], targets: [], canFix: false, needsChoice: false, manual: "",
        skipped: this.attentionSkipped.includes(item.id) };
      if (item.kind === "budget") {
        const { listing_chars: chars, chars_to_free: over, budget } = item.listing;
        return { ...base, title: "Claude Code’s skill list may be over its budget", label: "Over budget",
          line: "Claude Code lists every skill’s name and description to the model. This list is longer than its estimated room, so some descriptions may be cut.",
          look: { evidence: [
              `The list is about ${this.fmt(chars)} characters; the estimated budget is ${this.fmt(budget?.budget_chars_estimate ?? 0)}.`,
              over ? `About ${this.fmt(over)} characters over. This is an estimate, not a measurement.` : "This is an estimate, not a measurement.",
            ], links: [{ label: "Open Quality", href: Router.toolHref("quality") }],
            ask: { tool: "ai-budget", label: "Fit with AI", target: null, seed: "" } } };
      }
      if (item.kind === "code-failed") {
        return { ...base, title: "Installed skills weren’t checked for hidden code", label: "Not checked",
          line: "Sneck couldn’t finish reading the scripts inside your installed skills. Check again, or open Quality.",
          look: { evidence: [], links: [{ label: "Open Quality", href: Router.toolHref("quality") }] } };
      }
      if (item.kind === "unseen") return { ...base, ...this.claudeUnseenDetail() };
      if (item.kind === "lines") return { ...base, ...this.projectLinesDetail(item.project) };
      if (item.kind === "lines-failed") {
        return { ...base, title: "Some project instructions weren’t checked", label: "Not checked",
          line: "Sneck couldn’t check every CLAUDE.md, AGENTS.md and GEMINI.md in your projects for out-of-date lines.",
          look: { evidence: item.failed.slice(0, MAX_LISTED).map((project) => project.name + ": " + project.not_checked), links: [] } };
      }
      const [a, b] = item.finding.instances;
      const evidence = item.finding.evidence || {};
      if (item.kind === "code") {
        const found = (evidence.signals || []).map((signal) => `${signal.text} ${signal.evidence}`);
        return { ...base, title: `${a.name} may run code you can’t see`, label: "Hidden code",
          line: "This skill matches a pattern used to hide code. Ordinary skills can match too, so read these lines before an agent uses it.",
          look: { evidence: [...new Set(found), "In " + (a.scope_label || a.scope) + (a.disabled ? ", turned off." : ".")],
            links: [{ label: "Open " + a.name, href: Router.skillHref(a.name) }],
            ask: { tool: "ai-explain", label: "Explain with AI", target: { scope: a.scope, name: a.name }, seed: "" } } };
      }
      const lines = [`${Math.round((Number(evidence.similarity) || 0) * 100)}% text match. This is a guess from names, descriptions and headings, not a confirmed duplicate.`];
      if (list(evidence.shared_name_features).length) lines.push("Their names share: " + list(evidence.shared_name_features).join(", ") + ".");
      if (list(evidence.shared_description_tokens).length) lines.push("Their descriptions share: " + list(evidence.shared_description_tokens).join(", ") + ".");
      return { ...base, title: `${a.name} and ${b.name} may overlap`, label: "May overlap",
        line: "An agent could pick the wrong one of these two, or they could say different things about the same job.",
        look: { evidence: lines,
          links: [{ label: "Open " + a.name, href: Router.skillHref(a.name) }, { label: "Open " + b.name, href: Router.skillHref(b.name) }],
          ask: { tool: "ai-overlap", label: "Ask AI to judge", target: { scope: a.scope, name: a.name },
            seed: a.scope === b.scope ? JSON.stringify([a.name, b.name]) : "" } } };
    },
    claudeUnseenDetail() {
      const skills = this.claudeUnseen, copyable = skills.filter((skill) => skill.canCopy);
      return { title: "Claude Code can’t see " + this.plural(skills.length, "skill"), label: "Not seen",
        line: "They are in the shared folder, .agents/skills in your home folder, and not in Claude Code’s own. Claude Code doesn’t read the shared folder. Copy the ones you want it to use.",
        look: { evidence: [], links: [], note: "Each copy is separate, takes room in Claude Code’s skill list, and can be undone. The shared folder doesn’t change.",
          copies: skills.slice(0, MAX_LISTED).map(({ name, href, canCopy }) => ({ name, href, canCopy })), more: Math.max(0, skills.length - MAX_LISTED),
          copyAll: copyable.length > 1 && copyable.length <= Model.BATCH_LIMIT ? copyable.map(({ name }) => name) : null } };
    },
    projectLinesDetail(project) {
      const lines = new Set(project.lines.map((row) => row.source + ":" + row.line)).size;
      const found = [...new Set(project.lines.map((row) => `${row.source}, line ${row.line}: “${row.reference}”, ${row.reason}.`))];
      return { title: this.plural(lines, "line") + " in " + project.name + " may be out of date", label: "Out of date",
        line: "The project’s instructions name something it doesn’t have. Agents tend to follow such lines, so correct or remove them in the file.",
        look: { evidence: found.slice(0, MAX_LISTED).concat(found.length > MAX_LISTED ? [`And ${found.length - MAX_LISTED} more.`] : []), links: [] } };
    },
    attentionOptionKey(option) {
      const evidence = (copy) => [this.bodyKey(copy), copyFileState(copy)];
      return JSON.stringify([option.id, evidence(option.source), option.targets.map(evidence)]);
    },
    attentionLine(item) {
      if (item.type === "split") return "Choose which version the tracked places should use.";
      if (item.type === "unreadable") return "The file in " + item.agent.name + " is damaged, so the agent may not load this skill.";
      return item.agent.name + " has its own version. Other places share a different copy.";
    },
    attentionSelect(id) {
      const href = Router.routeHref("attention", { item: id });
      Router.replace(href);
      this.route = Router.parseRoute(href);
      this.clearAttentionReview();
      this.$nextTick(() => (document.getElementById("attention-detail-heading") || document.getElementById("h1"))?.focus());
    },
    clearAttentionReview() {
      this.attentionChoice = null;
      this.attentionCompare = "";
      this.attentionError = "";
    },
    attentionChoose(id) {
      const option = this.attentionOptions.find((row) => row.id === id);
      if (!option || this.busy) return;
      this.attentionCompare = "";
      this.attentionChoice = { issue: this.attentionItem.id, key: this.attentionOptionKey(option) };
    },
    attentionMove(step) {
      const items = this.attentionGroups.flatMap((group) => group.items);
      const index = items.findIndex((item) => item.id === this.attentionItem?.id);
      const next = items[index + step];
      if (next) this.attentionSelect(next.id);
    },
    attentionSkip() {
      const item = this.attentionItem;
      if (!item || this.busy || this.attentionItemIsFixed || this.attentionSkipped.includes(item.id)) return;
      this.attentionSkipped = [...this.attentionSkipped, item.id];
      this.attentionSelect(this.attentionToFix[0]?.id || this.attentionLooksShown[0]?.id || item.id);
    },
    attentionRecheck() {
      this.attentionError = "";
      return this.refresh();
    },
    attentionFix() {
      const item = this.attentionItem, option = this.attentionOption;
      if (!item || !option || this.busy || this.loading || this.loadError || this.attentionError || !this.attentionDetail.canFix) return;
      const originals = option.targets;
      const issueIds = this.tableProblems.filter(({ name, id, agent }) =>
        name === item.name && (id === item.id || originals.some((copy) => agent && columnScopes(agent).includes(copy.scope))));
      const skipped = this.attentionSkipped;
      const selection = this.route.item;
      const visit = this.screenVisit;
      this.attentionError = "";
      return this.change("copy", { sources: [option.source], scopes: originals.map((copy) => copy.scope), originals,
        keys: originals.map((copy) => tableKey(copy.name, copy.scope)), message: "Fixed " + item.name + ".",
        onVerified: () => {
          const resolved = issueIds.filter((issue) => !this.tableProblems.some((live) => live.id === issue.id));
          const nowFixed = new Set(resolved.map(({ id }) => id));
          this.attentionFixed = [...this.attentionFixed.filter((row) => !nowFixed.has(row.id)), ...resolved];
          this.attentionSkipped = this.attentionSkipped.filter((id) => !nowFixed.has(id));
          if (visit === this.screenVisit && this.route.item === selection && nowFixed.has(item.id)) {
            this.attentionSelect(this.attentionToFix[0]?.id || this.attentionItems[0]?.id || null);
          }
          if (!nowFixed.has(item.id)) return "Copies changed. Check the remaining issues.";
        },
        onUndo: () => {
          const live = new Set(this.tableProblems.map(({ id }) => id));
          this.attentionFixed = this.attentionFixed.filter(({ id }) => !live.has(id));
          this.attentionSkipped = [...new Set([...this.attentionSkipped, ...skipped.filter((id) => live.has(id))])];
          if (visit === this.screenVisit && live.has(item.id)) this.attentionSelect(item.id);
        },
        onError: (failure) => {
          if (this.route.page !== "inbox") return false;
          this.attentionError = failure;
          return true;
        },
      });
    },
  },
});
})();
