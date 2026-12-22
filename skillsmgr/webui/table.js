/* The Skills table: columns, selection, panel and the batch changes. */
"use strict";

(function () {
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const Prefs = window.JackfieldPrefs;
const Router = Jack.router;
const { join, validName } = Model;

const TABLE_WORDS = Model.squareLabels;
// "Make these match" can cover hundreds of skills; the agent-specific facts are checked for the first few.
const BATCH_FACTS_LIMIT = 20;
const tableKey = (name, id) => name + ":" + id;
const columnScopes = (column) => column.scopes || [column.id];
const oneColumnCopy = (row, column) => {
  const matches = row.squareCopies.filter((copy) => columnScopes(column).includes(copy.scope));
  return matches.length === 1 ? matches[0] : null;
};
const tableWritable = (copy) => copy && !copy.readOnly && !copy.record.read_only &&
  copy.record.addressable !== false && copy.state !== "link" && validName(copy.name);
const tableSource = (copy) => tableWritable(copy) && copy.state !== "broken" && !!copy.hash;
const copyFileState = (copy) => copy.record.disabled ? "off" : "on";
const changesFileState = (source, target) => !target || copyFileState(source) !== copyFileState(target);
const replacementEffect = (source, targets) => {
  const changed = targets.filter((target) => changesFileState(source, target));
  return changed.length ? ` The skill file will be switched ${copyFileState(source)} in ${join(changed.map((target) => target.label))}.` : "";
};
const sharedColumn = (agent) => agent.id === "agents";
const tableAddressable = (row, agent) =>
  agent.writable && columnScopes(agent).length === 1 &&
  row.squareCopies.filter((copy) => columnScopes(agent).includes(copy.scope)).length <= 1;

function tableChoice(row, agent, columns) {
  const status = Model.squareStatus(row, agent);
  const copy = oneColumnCopy(row, agent);
  const groups = Model.squareCamps(row, columns);
  const fallback = row.squareCopies.find((c) => c.scope === "global" && tableSource(c));
  const source = groups.length && (groups.length === 1 || groups[0].length > groups[1].length)
    ? groups[0].find(tableSource) : groups.length ? null : fallback;
  const writable = tableAddressable(row, agent);
  const toggle = writable && !sharedColumn(agent) && tableWritable(copy) && ["on", "off"].includes(status);
  const add = writable && status === "missing" && !!source;
  return { row, agent, status, copy, groups, source, writable, toggle, add };
}

function panelWords(selection) {
  const { status, agent, copy, source, toggle, add, writable } = selection;
  const { name } = agent;
  const result = { line: "", after: "", primary: "Open skill", what: "", key: "", afterStatus: null };
  if (toggle) {
    const on = status === "on";
    const copies = selection.row.squareCopies.map((item) => item === copy
      ? { ...item, state: on ? "off" : "on", record: { ...item.record, disabled: on } } : item);
    const after = Model.squareStatus({ ...selection.row, squareCopies: copies }, agent);
    return { line: on ? name + " can use this skill." : name + " skips this skill.",
      after: TABLE_WORDS[after], afterStatus: after,
      primary: (on ? "Turn off in " : "Turn on in ") + name, key: "Space",
      what: on ? "The file is renamed so " + name + " skips it. Nothing is deleted, and you can undo it."
        : "The file is renamed back so " + name + " can use it. You can undo it." };
  }
  if (add) {
    return { line: name + " doesn’t have this skill yet.", after: source.state === "off" ? "Off" : "On",
      afterStatus: source.state === "off" ? "off" : "on", primary: "Add to " + name, key: "Space",
      what: "A copy is made from " + source.label + " with its supporting files and on/off state. You can undo it." };
  }
  if (status === "settings") {
    const line = copy?.record.native_state?.consumer === "opencode"
      ? "The file is on, but an OpenCode permission rule denies this skill."
      : "The file is on, but " + name + "’s own settings switch this skill off.";
    return { ...result, line,
      after: "On", afterStatus: "on", primary: "Show the settings file", key: "Enter",
      what: "Sneck never changes agent settings files. Remove the line that turns it off, then refresh." };
  }
  if (status === "different" && source && copy && writable && tableWritable(copy)) {
    const line = selection.groups.length === 2 && selection.groups[1].length === 1
      ? name + " has its own version. The other places share one."
      : name + " has a different version from " + source.label + "’s copy.";
    return { ...result, line,
      after: "Same copy", afterStatus: "on", primary: "Compare the two versions", key: "Enter",
      what: (copy.state === "off" ? "This copy is also switched off. " : "") +
        "You choose which version wins. Nothing changes until you confirm." };
  }
  if (status === "unreadable" && source && copy && writable && tableWritable(copy)) {
    return { ...result, line: "The file in " + name + " is damaged, so " + name + " may not load it.",
      after: "Readable", afterStatus: "on", primary: "Preview a replacement", key: "Enter",
      what: "The replacement comes from " + source.label + ". The damaged folder goes to Trash." };
  }
  const message = sharedColumn(agent) ? "The shared folder has no switch of its own."
    : !writable || (copy && !tableWritable(copy)) ? "This square can’t safely identify one writable folder."
    : status === "missing" ? "There is no single readable source to copy."
    : status === "unreadable" ? "This file could not be read."
    : "Open the skill to see the available copies.";
  return { ...result, line: message };
}

const statusIsSplit = (status) => status === "version-1" || status === "version-2";

const skillCount = (n) => n === 1 ? "one skill" : n + " skills";
// Long lists of places are counted so the banner stays one short sentence.
const NAMED_PLACES = 3;

function differClause(items) {
  const byPlace = new Map();
  for (const item of items) byPlace.set(item.agent.name, (byPlace.get(item.agent.name) || 0) + 1);
  const places = [...byPlace.keys()], counts = new Set(byPlace.values());
  if (places.length > NAMED_PLACES) return places.length + " places have different copies";
  if (places.length === 1) return places[0] + " has a different copy of " + skillCount(byPlace.get(places[0]));
  if (counts.size === 1) return join(places) + " each have a different copy of " + skillCount([...counts][0]);
  return join(places) + " have different copies";
}

function unreadableClause(items) {
  if (items.length > 1) return items.length + " copies can’t be read";
  const { agent, name } = items[0];
  return sharedColumn(agent) || agent.kind === "project" ? "the copy of " + name + " in " + agent.name + " can’t be read"
    : agent.name + " can’t read its copy of " + name;
}

function attentionSentence(problems) {
  const of = (type) => problems.filter((item) => item.type === type);
  const differ = of("different"), split = of("split"), unreadable = of("unreadable"), clauses = [];
  if (differ.length) clauses.push(differClause(differ));
  if (split.length) clauses.push(split.length === 1 ? split[0].name + " has two versions, evenly split"
    : split.length + " skills have two evenly split versions");
  if (unreadable.length) clauses.push(unreadableClause(unreadable));
  if (!clauses.length) return "";
  const last = clauses.pop();
  const text = clauses.length ? clauses.join(", ") + ", and " + last : last;
  return (text.startsWith("the ") ? "The" + text.slice(3) : text) + ".";
}

Jack.table = { TABLE_WORDS, tableKey, columnScopes, oneColumnCopy, tableWritable, tableSource, copyFileState, replacementEffect, tableChoice };

Jack.feature({
  mounted() {
    if (!window.matchMedia) return;
    // Below this width the side panel is a modal sheet (layout.css uses the same query).
    const tablet = window.matchMedia("(width < 900px)");
    const setTableWidth = () => { this.tableNarrow = tablet.matches; };
    setTableWidth(); tablet.addEventListener("change", setTableWidth);
  },
  data() {
    return { tableMode: "", tableVersion: "", tableNarrow: false, tableStopAgent: "", readerReviewOpener: null,
      tableFirstSeen: Prefs.read("firstTable") === "yes" };
  },
  computed: {
    tableHero() { return this.route.page === "skills"; },
    tableColumns() {
      if (!this.m) return [];
      return Model.tableAgents(this.m.agents).map((column) => ({
        ...column, kind: sharedColumn(column) ? "shared" : column.kind,
        count: columnScopes(column).reduce((sum, id) => sum + (this.m.info(id)?.mine.length || 0), 0),
        canStop: !!this.trackAgent(column.id)?.tracked && this.trackTrackedCount > 1,
      }));
    },
    tableStatuses() {
      return new Map(this.shelfSkills.map((row) => [row, Model.squareStatuses(row, this.tableColumns)]));
    },
    tableProblems() { return Model.attentionItems(this.shelfSkills, this.tableColumns, null, this.tableStatuses); },
    tableProblemNames() { return new Set(this.tableProblems.map((item) => item.name)); },
    tableAttentionDetail() { return attentionSentence(this.tableProblems); },
    tableRows() {
      const columns = this.tableColumns, statusByRow = this.tableStatuses, problems = this.tableProblemNames;
      const app = this;
      const result = this.shelfSkills.map((row) => {
        const statuses = statusByRow.get(row);
        const out = {
          name: row.name, description: row.description, category: row.category, tokens: row.tokens,
          places: row.tools.length, attention: problems.has(row.name),
        };
        /* Only 50 rows are painted at a time. The rest of the library needs
         * the fields above for counting, sorting and filtering; the cell
         * objects and the two display strings are made on first read and then
         * cached as plain values. The first frame therefore allocates them
         * for the visible rows, and every later reader sees the same values. */
        const lazy = (key, make) => Object.defineProperty(out, key, {
          configurable: true, enumerable: true,
          get() {
            const value = make();
            Object.defineProperty(out, key, { value, writable: true, configurable: true, enumerable: true });
            return value;
          },
        });
        lazy("presentIn", () => row.tools.map((copy) => app.agentOf(copy.scope).name).join(" "));
        lazy("verdict", () => Model.rowVerdict(row, columns, null, statuses));
        lazy("cells", () => Object.fromEntries(columns.map((agent, index) => {
          const status = statuses[index];
          return [agent.id, { status, label: TABLE_WORDS[status], actionable: ["on", "off", "missing"].includes(status) }];
        })));
        return out;
      });
      /* The model already put these rows in name order. A checked, non-enumerable
       * flag lets the table skip re-sorting them on the first paint without
       * changing the array's contents or its behaviour for callers that pass
       * their own (unsorted) rows. The check is linear, not a sort. */
      let sorted = true;
      for (let i = 1; i < result.length && sorted; i++) {
        if (result[i - 1].name.localeCompare(result[i].name) > 0) sorted = false;
      }
      Object.defineProperty(result, "sortedByName", { value: sorted, enumerable: false, configurable: true });
      return result;
    },
    tableSelected() {
      const value = this.route.selected || "";
      const index = value.lastIndexOf(":");
      if (index < 1) return null;
      const name = value.slice(0, index);
      if (this.route.page === "skill" && name !== this.route.name) return null;
      const row = this.m?.byName.get(name);
      const agent = this.tableColumns.find((column) => column.id === value.slice(index + 1));
      return row && agent ? tableChoice(row, agent, this.tableColumns) : null;
    },
    tableSelection() {
      return this.tableSelected ? { name: this.tableSelected.row.name, agent: this.tableSelected.agent.id } : null;
    },
    tableSheetOpen() { return this.tableNarrow && (!!this.tablePanel || !!this.aiPanel); },
    tableCopiesToReplace() {
      const s = this.tableSelected;
      if (!s) return [];
      if (statusIsSplit(s.status)) {
        const chosen = s.groups[Number(this.tableVersion) - 1];
        return chosen ? s.groups.flat().filter((copy) => copy.hash !== chosen[0].hash) : [];
      }
      return this.tableVersion === "current" ? s.groups[0] || [] : s.copy ? [s.copy] : [];
    },
    tablePreviewSource() {
      const s = this.tableSelected;
      if (!s) return null;
      if (statusIsSplit(s.status)) return s.groups[Number(this.tableVersion) - 1]?.find(tableSource);
      return this.tableVersion === "current" ? s.copy : s.source;
    },
    tableComparisonCopies() {
      const s = this.tableSelected;
      if (!s) return [];
      if (this.tableMode === "split-compare" && statusIsSplit(s.status)) {
        return s.groups.map((group) => group.find((copy) => this.bodyFetchable(copy)) || group[0]);
      }
      if (this.tableMode === "preview" && s.source && s.copy && ["different", "unreadable"].includes(s.status)) {
        return s.status === "different" ? [s.source, s.copy] : [s.source];
      }
      return [];
    },
    tablePanel() {
      if (this.tableStopAgent) {
        const confirm = this.trackLeaving(this.tableStopAgent);
        if (confirm?.agent.tracked) return { state: "stop-tracking", skill: confirm.title, agent: confirm.agent.name,
          mark: Model.agentMark(confirm.agent.id, confirm.agent.name).mark, confirm,
          primaryDisabled: this.busy || this.trackLastAgent(confirm.agent) };
      }
      const s = this.tableSelected;
      if (!s) return null;
      const { row, agent, status, copy } = s, key = tableKey(row.name, agent.id);
      const panel = {
        agent: agent.name, mark: agent.mark, initials: agent.initials, skill: row.name,
        path: Model.homePath(copy?.path || agent.path || ""), now: TABLE_WORDS[status], nowStatus: status,
        others: this.tableColumns.filter((other) => other.id !== agent.id).map((other) => ({
          ...other, path: "", status: Model.squareStatus(row, other),
        })),
        ...panelWords(s),
      };
      if (this.tableWorking.includes(key)) return { ...panel, state: "working", line: this.tableWorkingLine || "Checking the changed files…" };
      if (this.tableError?.key === key) return { ...panel, state: "failed", ...this.tableError };
      return this.tableReviewPanel(panel, s);
    },
    /* What the side panel asks for wherever it is shown. Closing and opening the
     * skill differ between the table and the reader, so each wires its own. */
    tablePanelListeners() {
      return {
        primary: () => this.tablePrimary(), confirm: () => this.tableConfirm(), "confirm-stop": () => this.tableConfirmStop(),
        "choose-camp": (id) => this.tableChooseCamp(id), "compare-split": () => this.tableCompareSplit(),
        "look-again": () => this.refresh({ showChanges: true }), "open-folder": () => this.tableFolder(),
        why: () => this.tableOpenSkill("why"), "cancel-preview": () => this.tableCancelPreview(),
      };
    },
    tableNotices() {
      const result = [];
      if (this.diskChanges.length) result.push({ key: "disk", title: this.plural(this.diskChanges.length, "skill changed") +
        " on disk", text: "since this page loaded.", actions: [{ label: "Refresh", action: "refresh" }] });
      return result.concat(this.trackNotices);
    },
  },
  methods: {
    tableResetReview() {
      this.tableStopAgent = "";
      this.tableMode = ""; this.tableVersion = ""; this.tableError = null;
    },
    showTableFirst() {
      this.tableFirstSeen = true;
      Prefs.write("firstTable", "yes");
    },
    tableView(options) {
      const route = this.route;
      if (route.page !== "skills" && route.page !== "skill") return;
      const href = route.page === "skill"
        ? Router.skillHref(route.name, "", { ...this.readerRouteOptions(), sel: options.sel })
        : Router.routeHref("skills", options);
      if (href === route.href) return;
      if (this.route.selected !== (options.sel || null)) {
        this.tableMode = ""; this.tableVersion = ""; this.tableError = null;
      }
      Router.replace(href);
      this.route = Router.parseRoute(href);
    },
    tableSelect(selection) {
      this.readerReviewOpener = null;
      this.tableStopAgent = "";
      this.tableView({ ...this.tableRouteOptions(), sel: tableKey(selection.name, selection.agent) });
      if (selection.primary && (this.tableSelected?.toggle || this.tableSelected?.add)) this.tablePrimary();
    },
    tableRouteOptions() { const r = this.route; return { q: r.search, agent: r.agent, only: r.only, sel: r.selected }; },
    tableClose() {
      this.readerReviewOpener = null;
      this.tableStopAgent = "";
      if (this.route.page === "skills" && this.tableSelected && !this.tableFirstSeen) this.showTableFirst();
      this.tableView({ ...this.tableRouteOptions(), sel: null });
    },
    tableReviewPanel(panel, s) {
      if (this.tableMode === "preview" && s.source && s.copy && ["different", "unreadable"].includes(s.status)) {
        const targets = this.tableCopiesToReplace, source = this.tablePreviewSource;
        const compare = s.status === "different";
        const required = this.tableComparisonCopies;
        const read = required.filter((copy) => this.bodyReady(copy))
          .map((copy) => ({ id: copy.scope, name: copy.label, text: this.bodyOf(copy) }));
        const comparisonPending = read.length < required.length;
        const comparisonFailure = required.some((copy) => this.bodyErrorOf(copy));
        return { ...panel, state: "preview", comparison: read, versionChoices: compare ? [
          { id: "reference", label: "Keep " + s.source.label + "’s version" },
          { id: "current", label: "Keep " + s.agent.name + "’s version" },
        ] : [], selectedVersion: this.tableVersion,
        preview: comparisonFailure ? "The instructions couldn’t be read. Go back and try again."
          : comparisonPending ? (compare ? "Reading the two versions…" : "Reading the replacement…")
          : targets.length && (!compare || this.tableVersion) ? "Replace copies in " + join(targets.map((copy) => copy.label)) +
          ". The current folders go to Trash." + replacementEffect(source, targets) : "Choose the version to keep.",
        primary: compare ? "Make copies match" : "Replace this copy",
        primaryDisabled: this.busy || comparisonPending || (compare && !this.tableVersion) || !source || !targets.length || !this.canReplaceTableCopies(targets) };
      }
      if (statusIsSplit(s.status)) {
        const comparison = this.tableComparisonCopies.map((copy, index) => ({
          id: String(index + 1), name: "Version " + (index + 1), text: this.bodyOf(copy),
          ready: this.bodyReady(copy), failed: !this.bodyFetchable(copy) || !!this.bodyErrorOf(copy),
        }));
        const targets = this.tableCopiesToReplace, source = this.tablePreviewSource;
        return { ...panel, state: "split", line: "This skill has two versions. Pick the one to keep.",
          primary: "Make all " + s.groups.flat().length + " match", selectedCamp: this.tableVersion || null,
          camps: s.groups.map((group, i) => ({ id: String(i + 1), title: "Version " + (i + 1),
            detail: join(group.map((copy) => copy.label + (copyFileState(copy) === "off" ? " (off)" : ""))),
            facts: this.plural(group.length, "copy", "copies"), action: "Keep version " + (i + 1) })),
          comparison, preview: targets.length ? join(targets.map((copy) => copy.label)) +
            " will get this version. Their current folders go to Trash." + (source ? replacementEffect(source, targets) : "") : "",
          primaryDisabled: this.busy || !source || comparison.some((version) => !version.ready) || !this.canReplaceTableCopies(targets) };
      }
      if (s.status === "unknown") {
        return { ...panel, state: "unknown", line: "The last steps can’t be confirmed.", checks: [
          { label: "Folder entry exists", status: s.copy ? "on" : "unknown", detail: s.copy ? "Found" : "Unknown" },
          { label: "Document can be read", status: s.copy?.hash ? "on" : "unknown", detail: s.copy?.hash ? "Readable" : "Unknown" },
          { label: "Agent’s settings allow it", status: "unknown", detail: "Unknown" },
          { label: "Actually loaded", status: "unknown", detail: "Unknown" },
        ], what: "Check the skill and the agent’s settings, then look again." };
      }
      if (s.status === "on" && ["cursor", "antigravity", "custom"].some((prefix) => s.agent.id.startsWith(prefix))) {
        panel.what += " " + s.agent.name + "’s own settings aren’t checked.";
      }
      return { ...panel, primaryDisabled: this.busy };
    },
    canReplaceTableCopies(copies) {
      return copies.length > 0 && copies.every((copy) => {
        const row = this.m.byName.get(copy.name), agent = this.m.agent(copy.scope);
        return tableWritable(copy) && agent?.writable && row.squareCopies.filter((c) => c.scope === copy.scope).length === 1;
      });
    },
    tablePrimary() {
      const s = this.tableSelected;
      if (!s || this.busy) return;
      if (this.tableError?.key === tableKey(s.row.name, s.agent.id)) {
        const verify = this.tableError.verify;
        this.tableError = null;
        if (verify) { this.refresh({ showChanges: true }); return; }
        if (statusIsSplit(s.status)) return;
      }
      if (s.toggle) {
        this.change("toggle", { copy: s.copy, enable: s.status === "off", keys: [tableKey(s.row.name, s.agent.id)],
          working: (s.status === "off" ? "Turning on in " : "Turning off in ") + s.agent.name + "…",
          message: s.row.name + (s.status === "off" ? " turned on in " : " turned off in ") + s.agent.name + "." });
      } else if (s.add) {
        this.change("copy", { sources: [s.source], scopes: columnScopes(s.agent), originals: [],
          working: "Adding to " + s.agent.name + "…", failureTitle: "Couldn’t add it",
          keys: [tableKey(s.row.name, s.agent.id)], message: s.row.name + " added to " + s.agent.name + "." });
      } else if (["different", "unreadable"].includes(s.status) && s.source && s.copy && s.writable && tableWritable(s.copy)) {
        this.tableMode = "preview";
        this.tableVersion = s.status === "unreadable" ? "reference" : "";
        this.ensureBodies(this.tableComparisonCopies);
      } else this.tableOpenSkill(s.status === "settings" ? "why" : "");
    },
    tableChooseCamp(id) {
      this.tableVersion = id;
    },
    tableCompareSplit() {
      const s = this.tableSelected;
      if (!s || !statusIsSplit(s.status)) return;
      this.tableMode = "split-compare";
      this.ensureBodies(this.tableComparisonCopies);
    },
    tableConfirm() {
      const s = this.tableSelected, source = this.tablePreviewSource, originals = this.tableCopiesToReplace;
      if (!s || !source || !this.canReplaceTableCopies(originals) || this.busy) return;
      if (this.tablePanel?.primaryDisabled) return;
      const scopes = originals.map((copy) => copy.scope);
      this.tableMode = ""; this.tableVersion = "";
      this.change("copy", { sources: [source], scopes, originals,
        keys: [tableKey(s.row.name, s.agent.id), ...scopes.map((id) => tableKey(s.row.name, id))],
        message: s.row.name + " now matches in " + join(originals.map((copy) => copy.label)) + "." });
    },
    tableOpenSkill(screen = "") {
      const s = this.tableSelected;
      if (!s) return;
      if (!screen && this.route.page === "skill") this.closeReaderSquare();
      else Router.go(Router.skillHref(s.row.name, screen, this.route.page === "skill" ? this.readerRouteOptions() : {}));
    },
    tableOpenNamed(name) { if (name) Router.go(Router.skillHref(name)); },
    tableCancelPreview() { this.tableMode = ""; this.tableVersion = ""; },
    tableFolder() {
      const s = this.tableSelected;
      if (!s) return;
      const folder = s.copy?.path || this.scopes.find((scope) => scope.id === s.agent.id)?.path;
      if (!folder) return;
      const copied = navigator.clipboard?.writeText(folder);
      if (copied) copied.then(() => this.toast("Folder path copied."),
        () => this.toast("Select and copy the displayed folder path.", { err: true }));
    },
    tableTracking({ action, id, path }) {
      if (action === "refresh") this.refresh({ showChanges: true });
      else if (action === "dismiss-broken") this.trackBrokenSeen = true;
      else if (action === "remove-project") this.trackRemoveProject(path);
      else if (action === "track-found") this.trackFoundTrack(this.trackNewlyFound);
      else if (action === "found-later") this.trackFoundLater(this.trackNewlyFound);
      else if (action === "stop") {
        this.tableClose();
        this.tableStopAgent = id;
      }
      else if (action === "details") this.trackDetails(id);
      else if (action === "show-project") this.trackShow(path || null);
      else Router.go("#/settings/tracking");
    },
    async tableConfirmStop() {
      const agent = this.trackAgent(this.tableStopAgent);
      if (!agent?.tracked || this.trackLastAgent(agent) || this.busy) return;
      if (await this.stopTracking(agent.id) && this.tableStopAgent === agent.id) this.tableClose();
    },
    tableBatch({ names, agent: id }) {
      const agent = this.tableColumns.find((column) => column.id === id);
      if (!agent || !agent.writable || columnScopes(agent).length !== 1 || this.busy) return;
      if (names.length > Model.BATCH_LIMIT) return;
      const choices = names.map((name) => this.m.byName.get(name)).filter(Boolean)
        .map((row) => tableChoice(row, agent, this.tableColumns))
        .filter((s) => s.source && s.writable && s.source.scope !== id &&
          (s.status === "missing" || (["different", "unreadable"].includes(s.status) && tableWritable(s.copy))));
      if (!choices.length) { this.toast("Choose rows with a missing or different copy in " + agent.name + ".", { err: true }); return; }
      const originals = choices.map((s) => s.copy).filter(Boolean);
      const effects = choices.filter((choice) => changesFileState(choice.source, choice.copy));
      this.openDialog({ title: "Make these match in " + agent.name + "?", names: choices.map((choice) =>
        choice.row.name + (changesFileState(choice.source, choice.copy) ? " — skill file will be " + copyFileState(choice.source) : "")),
        namesLabel: choices.length === 1 ? "See the skill" : `See all ${choices.length} skills`, namesMono: true, confirm: "Make these match",
        lines: [this.plural(choices.length, "copy will match its reference version", "copies will match their reference versions") + ". Existing folders go to Trash.",
          `${choices.length - originals.length} new, ${originals.length} replaced.`,
          "The reference copy is the version most places in the table hold; if none has a readable copy, your library’s copy is used.",
          ...(effects.length ? ["The list shows the on/off state for " + this.plural(effects.length, "new or changed skill file") + "."] : []),
          ...(choices.length < names.length ? ["Only rows with an eligible reference and destination are included."] : [])],
        onConfirm: () => this.change("copy", { sources: choices.map((s) => s.source), originals, scopes: columnScopes(agent),
          keys: choices.map((s) => tableKey(s.row.name, id)), message: this.plural(choices.length, "copy", "copies") + " changed in " + agent.name + "." }),
        batchFacts: { agent: id, label: agent.name, total: choices.length, checked: 0, failed: 0, done: false, rows: [],
          pending: choices.slice(0, BATCH_FACTS_LIMIT).map((s) => ({ name: s.row.name, scope: s.source.scope, record: Vue.markRaw(s.source.record) })) } });
      this.loadBatchFacts(this.dialog);
    },
  },
});
})();
