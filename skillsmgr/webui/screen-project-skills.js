/* Project skills: choose which skills a project keeps, preview the changes,
 * apply them and undo. Loaded lazily like the other tool pages. */
"use strict";

window.Jackfield.register((app) => {
  const Domain = window.SkillManagerDomain;
  const Model = window.SkillsV2Model;
  const PAGE_SIZE = 100;
  const NAMES_PAGE = 200;
  const PLUGIN_NOTE = "Skills that come from Claude Code plugins are not affected.";
  const SESSION_NOTE = "Start a new session in each agent to see the change.";

  function joinNames(names) {
    const list = (Array.isArray(names) ? names : []).map(String);
    if (!list.length) return "";
    if (list.length === 1) return list[0];
    return list.slice(0, -1).join(", ") + " and " + list[list.length - 1];
  }

  function joinQuoted(names) {
    const list = (Array.isArray(names) ? names : []).map((name) => "“" + String(name) + "”");
    if (!list.length) return "";
    if (list.length === 1) return list[0];
    if (list.length === 2) return list[0] + " and " + list[1];
    return list.slice(0, -1).join(", ") + " and " + list[list.length - 1];
  }

  function previewGroupOf(agent) {
    if (agent.status === "will-change") return "will";
    if (agent.status === "no-change") return "same";
    return "need";
  }

  function appliedGroupOf(agent, state) {
    if (state === "changed") return "changed";
    if (state === "unchanged") return "same";
    return "need";
  }

  const AGENT_PLAN = `
    <article v-for="agent in groupDetailAgents(group)" :key="agent.id" class="ps-plan-agent">
      <header class="ps-plan-head">
        <span class="ps-plan-name">
          <span class="ps-agent-ico sm-ag" :data-a="agentMark(agent.id, agent.name).mark" aria-hidden="true">{{ agentMark(agent.id, agent.name).initials }}</span>
          <strong>{{ agent.name }}</strong>
          <span class="ps-plan-result">{{ changeNumbers(agent, agent.past) }}</span>
        </span>
      </header>
      <p v-if="agent.file" class="ps-plan-file">
        <code translate="no">{{ agent.file }}</code>
        <span v-if="agent.creates_file" class="ps-file-tag">New file</span>
        <span v-if="agent.creates_folder" class="ps-file-tag">New folder</span>
        <span v-if="agent.shared_file" class="ps-file-tag">Shared with your team if you commit it</span>
      </p>
      <p v-if="agent.saving && agent.saving.tokens > 0" class="ps-plan-line">About {{ fmtNumber(agent.saving.tokens) }} fewer tokens in the skill list (estimate)</p>
      <template v-if="agent.command || agent.snippet">
        <p class="ps-code-note">{{ codeNote(agent) }}</p>
        <div class="ps-codebox">
          <pre class="ps-code" tabindex="0">{{ codeDisplay(agent) }}</pre>
          <button type="button" class="sm-btn ps-copy" :aria-label="copyButtonLabel(copyKey(agent), agent, agent.command ? 'command' : 'snippet')" @click="copyText(copyKey(agent), copyTextValue(agent))">{{ copyButtonLabel(copyKey(agent), agent, agent.command ? 'command' : 'snippet') }}</button>
        </div>
        <p v-if="copyFailed === copyKey(agent)" class="ps-plan-line">Could not copy. Select the text and copy it.</p>
      </template>
      <p v-if="agent.reason" class="ps-plan-line ps-plan-reason">{{ agent.reason }}</p>
      <p v-if="agent.still_off && agent.still_off.length" class="ps-plan-line ps-still">Still off: {{ joinQuoted(agent.still_off) }}. Another settings layer turns {{ agent.still_off.length === 1 ? 'it' : 'them' }} off.</p>
      <ul v-if="previewNotes(agent).length" class="ps-notes">
        <li v-for="note in previewNotes(agent)" :key="note">{{ note }}</li>
      </ul>
      <details class="ps-more" @toggle="toggleDetails(agent.id, $event)">
        <summary>Names and the exact file change</summary>
        <div v-if="openDetails[agent.id]" class="ps-more-body">
          <template v-if="agent.turn_off && agent.turn_off.length">
            <p class="ps-names"><strong>Turns off ({{ agent.turn_off.length }}):</strong> {{ namesText(agent.id, 'off', agent.turn_off) }}</p>
            <button v-if="nameMore(agent.id, 'off', agent.turn_off)" type="button" class="sm-btn ps-names-more" @click="showMoreNames(agent.id, 'off')">Show {{ nameMore(agent.id, 'off', agent.turn_off) }} more names</button>
          </template>
          <template v-if="agent.turn_on && agent.turn_on.length">
            <p class="ps-names"><strong>Turns back on ({{ agent.turn_on.length }}):</strong> {{ namesText(agent.id, 'on', agent.turn_on) }}</p>
            <button v-if="nameMore(agent.id, 'on', agent.turn_on)" type="button" class="sm-btn ps-names-more" @click="showMoreNames(agent.id, 'on')">Show {{ nameMore(agent.id, 'on', agent.turn_on) }} more names</button>
          </template>
          <template v-if="agent.stay_on && agent.stay_on.length">
            <p class="ps-names"><strong>Stays on ({{ agent.stay_on.length }}):</strong> {{ namesText(agent.id, 'stay', agent.stay_on) }}</p>
            <button v-if="nameMore(agent.id, 'stay', agent.stay_on)" type="button" class="sm-btn ps-names-more" @click="showMoreNames(agent.id, 'stay')">Show {{ nameMore(agent.id, 'stay', agent.stay_on) }} more names</button>
          </template>
          <template v-if="agent.still_off && agent.still_off.length">
            <p class="ps-names"><strong>Still off ({{ agent.still_off.length }}):</strong> {{ namesText(agent.id, 'still', agent.still_off) }}</p>
            <button v-if="nameMore(agent.id, 'still', agent.still_off)" type="button" class="sm-btn ps-names-more" @click="showMoreNames(agent.id, 'still')">Show {{ nameMore(agent.id, 'still', agent.still_off) }} more names</button>
          </template>
          <p v-if="agent.diff_note" class="ps-plan-line">{{ diffNote(agent) }}</p>
          <pre v-if="agent.diff" class="ps-diff" tabindex="0"><span v-for="line in diffRows(agent.diff)" :key="line.key" :class="line.tone">{{ line.text }}</span></pre>
          <p v-if="!agent.diff && !(agent.turn_off && agent.turn_off.length) && !(agent.turn_on && agent.turn_on.length)" class="ps-plan-line">No file change.</p>
        </div>
      </details>
    </article>`;

  app.component("jf-project-skills-screen", {
    props: {
      groupsOn: { type: Object, default: () => ({}) },
      trackingReady: { type: Boolean, default: true },
      trackingError: { type: String, default: "" },
      catalog: { type: Object, default: () => ({ profiles: {} }) },
      locale: { type: String, default: "en" },
    },
    emits: ["tool-group", "retry-tracking"],
    data() {
      return {
        alive: true, started: false, listLoaded: false,
        listGen: 0, loadGen: 0, previewGen: 0, applyGen: 0, undoGen: 0,
        projects: [], project: "", listLoading: false, listError: "",
        data: null, loading: false, loadError: "",
        step: "form",
        agentChoice: {}, agentsOpen: false,
        kept: new Set(),
        query: "", limit: PAGE_SIZE,
        profileName: "",
        preview: null, previewed: null, previewing: false, previewError: "",
        pausePlan: null, pauseError: "",
        applying: false, applyError: "",
        applied: null,
        undoing: false, undoError: "",
        undoOutcome: null,
        notice: "", noticeError: false, live: "", copied: "", copyFailed: "", pointerFocus: false, barStuck: false, barRaf: 0,
        openDetails: {}, nameLimits: {},
      };
    },
    computed: {
      busy() { return this.listLoading || this.loading || this.previewing || this.applying || this.undoing; },
      projectSelectDisabled() { return this.applying || this.undoing; },
      offGroup() {
        if (Model.toolAvailable(this.groupsOn || {}, "project-skills")) return null;
        const group = Model.toolGroups.find((item) => item.items.some((tool) => tool.id === "project-skills"));
        if (!group) return null;
        const named = Model.advancedDirectory.find((item) => item.key === group.key);
        return {
          key: group.key, name: (named && named.label) || group.label || "",
          others: group.items.filter((item) => item.id !== "project-skills").map((item) => item.name),
        };
      },
      projectRow() { return this.projects.find((row) => row.path === this.project) || null; },
      projectUnusable() { return !!this.data && !!this.projectRow && this.projectRow.status !== "ok"; },
      projectReason() {
        return (this.projectRow && this.projectRow.reason) || (this.data && this.data.write_reason) || "This project can’t be used.";
      },
      writeReason() { return (this.data && this.data.write_reason) || ""; },
      skills() { return Array.isArray(this.data && this.data.skills) ? this.data.skills : []; },
      agents() { return Array.isArray(this.data && this.data.agents) ? this.data.agents : []; },
      controllableAgents() { return this.agents.filter((agent) => agent.mode !== "unsupported"); },
      unsupportedAgents() { return this.agents.filter((agent) => agent.mode === "unsupported"); },
      unsupportedLine() {
        const names = this.unsupportedAgents.map((agent) => agent.name);
        return names.length ? `${joinNames(names)} can’t be set per project` : "";
      },
      notControllable() { return Array.isArray(this.data && this.data.not_controllable) ? this.data.not_controllable : []; },
      lastChange() { return (this.data && this.data.last_change) || null; },
      showForm() { return !!this.data && !this.projectUnusable && this.step === "form"; },
      selectedAgentIds() {
        return this.controllableAgents.filter((agent) => this.agentChoice[agent.id]).map((agent) => agent.id);
      },
      selectedAgentSummary() {
        const names = this.controllableAgents.filter((agent) => this.agentChoice[agent.id]).map((agent) => agent.name);
        if (!names.length) return "No agents chosen";
        if (names.length === 1) return `For ${names[0]}`;
        if (names.length === 2) return `For ${names[0]} and ${names[1]}`;
        return `For ${names[0]}, ${names[1]} and ${names.length - 2} more`;
      },
      pluginNote() {
        const list = this.step !== "form" && this.preview ? (this.preview.agents || []) : this.agents;
        return list.some((agent) => agent.id === "claude-code") ? PLUGIN_NOTE : "";
      },
      showPluginNote() { return !!this.pluginNote; },
      keptSkillCount() {
        let count = 0;
        for (const skill of this.skills) if (this.kept.has(skill.name)) count++;
        return count;
      },
      offCount() { return Math.max(0, this.skills.length - this.keptSkillCount); },
      offForChosenCount() {
        const chosen = new Set(this.selectedAgentIds);
        if (!chosen.size) return 0;
        let count = 0;
        for (const skill of this.skills) {
          if (this.kept.has(skill.name)) continue;
          const agents = Array.isArray(skill.agents) ? skill.agents : [];
          if (agents.some((id) => chosen.has(id))) count++;
        }
        return count;
      },
      countLabel() { return `${this.fmtNumber(this.keptSkillCount)} of ${this.fmtNumber(this.skills.length)} kept`; },
      barCountLine() {
        if (!this.skills.length) return "No skills found here";
        if (!this.selectedAgentIds.length) return "No agents chosen";
        if (!this.offCount) return "Every skill kept";
        const off = this.offForChosenCount;
        if (!off) return "Nothing to turn off for the chosen agents";
        return `${this.fmtNumber(off)} ${off === 1 ? "skill" : "skills"} will be off here`;
      },
      filteredSkills() {
        const terms = String(this.query || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
        if (!terms.length) return this.skills;
        return this.skills.filter((skill) => {
          const text = (String(skill.name || "") + " " + String(skill.description || "")).toLowerCase();
          return terms.every((term) => text.includes(term));
        });
      },
      visibleSkills() { return this.filteredSkills.slice(0, this.limit); },
      remainingSkills() { return Math.max(0, this.filteredSkills.length - this.limit); },
      shownCountLabel() {
        return `Showing ${this.fmtNumber(Math.min(this.limit, this.filteredSkills.length))} of ${this.fmtNumber(this.filteredSkills.length)}`;
      },
      profileOptions() {
        const profiles = (this.catalog && this.catalog.profiles) || {};
        return Object.entries(profiles).map(([name, value]) => ({
          name, count: Array.isArray(value && value.skills) ? value.skills.length : 0,
        })).sort((a, b) => a.name.localeCompare(b.name));
      },
      skillsOffForChosen() {
        const chosen = new Set(this.selectedAgentIds);
        if (!chosen.size) return [];
        return this.skills.filter((skill) => {
          const agents = Array.isArray(skill.agents) ? skill.agents : [];
          const on = Array.isArray(skill.on) ? skill.on : [];
          return agents.some((id) => chosen.has(id) && !on.includes(id));
        });
      },
      pauseAgents() { return this.controllableAgents.filter((agent) => agent.mode === "write"); },
      pauseDisabledReason() {
        if (!this.data || this.projectUnusable) return "";
        if (!this.skills.length) return "There are no skills in this project to pause.";
        if (!this.selectedAgentIds.length) return "Choose at least one agent first.";
        const chosen = new Set(this.selectedAgentIds);
        if (this.pauseAgents.some((agent) => chosen.has(agent.id))) return "";
        const names = this.pauseAgents.map((agent) => agent.name);
        return names.length ? `Sneck can pause ${joinNames(names)} for you. Choose one of them.`
          : "Sneck can’t pause any of your tracked agents for you.";
      },
      pauseNotPaused() { return this.pausePlan && this.pausePlan.pause ? this.pausePlan.pause.not_paused || [] : []; },
      previewDisabledReason() {
        if (!this.data) return this.loading ? "Wait until this project has loaded." : "";
        if (this.projectUnusable) return this.projectReason;
        if (!this.agents.length) return "No agents are tracked. Choose agents in What to track first.";
        if (!this.selectedAgentIds.length) return "Choose at least one agent.";
        if (!this.skills.length) return "There are no skills in this project to choose.";
        if (this.offForChosenCount || this.skillsOffForChosen.some((skill) => this.kept.has(skill.name))) return "";
        return this.offCount ? "The chosen agents don’t read the skills you unticked."
          : "Every skill is kept, so there is nothing to change.";
      },
      previewMissing() {
        const missing = this.preview && this.preview.missing;
        if (!Array.isArray(missing) || !missing.length) return [];
        // A skill only unchosen agents read is not missing; it is just not part of this change.
        const chosen = new Set((this.preview.agents || []).map((agent) => agent.id));
        const elsewhere = new Set();
        for (const skill of this.skills) {
          const agents = Array.isArray(skill.agents) ? skill.agents : [];
          if (agents.length && !agents.some((id) => chosen.has(id))) elsewhere.add(skill.name);
        }
        return missing.filter((name) => !elsewhere.has(name));
      },
      previewMissingText() {
        if (!this.previewMissing.length) return "";
        return `Not available to change for these agents: ${joinQuoted(this.previewMissing)}. Reload the page to see the current list.`;
      },
      previewHasAction() {
        return (this.preview && this.preview.agents || []).some((agent) => agent.status === "manual-step" || agent.status === "blocked");
      },
      zeroKeepSentence() {
        if (!this.preview || !Array.isArray(this.preview.keep) || this.preview.keep.length) return "";
        return "You chose to keep no skills.";
      },
      previewGroups() {
        if (!this.preview) return [];
        const groups = [
          { key: "will", title: "Sneck will change", icon: "ok", agents: [] },
          { key: "need", title: "Needs you", icon: "arrow", agents: [] },
          { key: "same", title: "Not changed", icon: "off", agents: [] },
        ];
        const byKey = new Map(groups.map((group) => [group.key, group]));
        for (const agent of this.preview.agents || []) {
          const group = byKey.get(previewGroupOf(agent));
          if (group) group.agents.push({ ...agent, past: false });
        }
        return groups;
      },
      appliedGroups() {
        if (!this.applied || !this.preview) return [];
        const states = new Map((this.applied.agents || []).map((row) => [row.id, row.state]));
        const groups = [
          { key: "changed", title: "Changed", icon: "ok", agents: [] },
          { key: "need", title: "Still needs you", icon: "arrow", agents: [] },
          { key: "same", title: "Not changed", icon: "off", agents: [] },
        ];
        const byKey = new Map(groups.map((group) => [group.key, group]));
        for (const agent of this.preview.agents || []) {
          const state = states.get(agent.id) || "blocked";
          const group = byKey.get(appliedGroupOf(agent, state));
          if (group) group.agents.push({ ...agent, applyState: state, past: state === "changed" });
        }
        return groups;
      },
      appliedAnswer() {
        if (!this.applied) return "";
        if (this.applied.status === "paused") return this.applied.message || "";
        const agents = this.preview && this.preview.agents || [];
        const states = new Map((this.applied.agents || []).map((row) => [row.id, row.state]));
        const changed = agents.filter((agent) => states.get(agent.id) === "changed").map((agent) => agent.name);
        const need = agents.filter((agent) => {
          const state = states.get(agent.id);
          return state === "manual-step" || state === "blocked";
        }).map((agent) => agent.name);
        const session = " Start a new session in each agent to see the change.";
        if (changed.length && need.length) {
          return `Sneck changed ${joinNames(changed)}. You still need to do the steps for ${joinNames(need)}.${session}`;
        }
        if (changed.length) return `Sneck changed ${joinNames(changed)}.${session}`;
        if (need.length) return `Sneck didn’t change anything. You still need to do the steps for ${joinNames(need)}.`;
        return "Sneck didn’t change anything.";
      },
      applyAgents() {
        return (this.preview && this.preview.agents || []).filter((agent) => agent.status === "will-change");
      },
      applyLabel() {
        if (!this.applyAgents.length) return "";
        if (this.pausePlan) return this.pausePlan.pause.ready ? "Pause all skills" : "";
        return "Apply to " + joinNames(this.applyAgents.map((agent) => agent.name));
      },
      applyUnavailableReason() {
        if (!this.preview || this.applyLabel || this.pausePlan) return "";
        const list = this.preview.agents || [];
        if (list.some((agent) => agent.status === "manual-step" || agent.status === "blocked")) {
          return "Sneck can’t make these changes by itself. Follow the steps above.";
        }
        return "Nothing to change for the chosen agents and skills.";
      },
      appliedHeadline() {
        if (this.applied && this.applied.status === "paused") return "Skills paused";
        return this.applied && this.applied.status === "no-change" ? "Nothing changed" : "Changes applied";
      },
      lastChangeLine() {
        const change = this.lastChange;
        if (!change) return "";
        const applied = change.agents.filter((agent) => agent.state === "applied").map((agent) => agent.name);
        const missing = change.agents.filter((agent) => agent.state === "not-applied").map((agent) => agent.name);
        const changed = change.agents.filter((agent) => agent.state === "changed-since").map((agent) => agent.name);
        const parts = [`Last change: ${this.fmtDate(change.at)}.`];
        if (applied.length) parts.push(`Sneck changed ${joinNames(applied)}.`);
        if (missing.length) parts.push(`${joinNames(missing)} didn’t change.`);
        if (changed.length) parts.push(`${joinNames(changed)} changed after Sneck wrote it.`);
        if (!change.complete && !missing.length) parts.push("Sneck couldn’t confirm every agent.");
        return parts.join(" ");
      },
      undoOutcomeText() {
        const result = this.undoOutcome;
        if (!result) return "";
        const agents = Array.isArray(result.agents) ? result.agents : [];
        const restored = agents.filter((agent) => agent.state === "restored").map((agent) => agent.name);
        const changed = agents.filter((agent) => agent.state === "changed-since");
        const notApplied = agents.filter((agent) => agent.state === "not-applied").map((agent) => agent.name);
        if (result.status === "partly-undone") {
          const parts = [];
          if (restored.length) parts.push(`Sneck restored ${joinNames(restored)}.`);
          if (changed.length) {
            const names = changed.map((agent) => agent.name);
            parts.push(`${joinNames(names)} ${names.length === 1 ? "was" : "were"} left alone because the settings file changed after Sneck wrote it.`);
          }
          if (notApplied.length) parts.push(`${joinNames(notApplied)} ${notApplied.length === 1 ? "was" : "were"} not changed.`);
          return parts.join(" ");
        }
        if (result.status === "undone") {
          return restored.length ? `Sneck restored ${joinNames(restored)}.` : "Sneck put the settings file back as it was.";
        }
        if (changed.length) {
          const names = changed.map((agent) => agent.name);
          return `Nothing could be undone. ${joinNames(names)} changed after Sneck wrote it.`;
        }
        return "There was nothing left to undo.";
      },
    },
    watch: {
      trackingReady(ready) {
        if (ready && !this.started && this.alive) this.loadInitial();
      },
    },
    mounted() {
      if (this.trackingReady) this.loadInitial();
      if (typeof window !== "undefined" && window.addEventListener) {
        this._onBarScroll = () => {
          if (this.barRaf) return;
          const raf = typeof requestAnimationFrame === "function" ? requestAnimationFrame : (fn) => setTimeout(fn, 16);
          this.barRaf = raf(() => { this.barRaf = 0; this.updateBarStuck(); });
        };
        window.addEventListener("scroll", this._onBarScroll, { passive: true });
        window.addEventListener("resize", this._onBarScroll);
      }
    },
    updated() { this.updateBarStuck(); },
    beforeUnmount() {
      this.alive = false;
      if (typeof window !== "undefined" && window.removeEventListener && this._onBarScroll) {
        window.removeEventListener("scroll", this._onBarScroll);
        window.removeEventListener("resize", this._onBarScroll);
      }
      if (this.barRaf && typeof cancelAnimationFrame === "function") cancelAnimationFrame(this.barRaf);
      this.listLoading = false; this.loading = false;
      this.previewing = false; this.applying = false; this.undoing = false;
      this.live = "";
      this.listGen++; this.loadGen++; this.previewGen++; this.applyGen++; this.undoGen++;
    },
    methods: {
      joinNames, joinQuoted,
      fmtNumber(value) { return Domain.formatNumber(Number(value) || 0, this.locale); },
      fmtDate(value) {
        const date = value instanceof Date ? value : new Date(value);
        if (Number.isNaN(date.getTime())) return String(value || "Date unavailable");
        try { return Domain.formatDate(date, this.locale, { dateStyle: "medium", timeStyle: "short" }); }
        catch (_) { return String(value || "Date unavailable"); }
      },
      friendly(message) {
        const text = String(message || "Something went wrong.");
        return text.replace(/(?:\/[^\s'":]+)+\/([^\s'":/]+)/g, "$1")
          .replace(/traceback|(?:UnicodeDecode|Recursion|Permission|FileNotFound|Operational)Error|\[Errno \d+\]/gi,
            "The operation could not be completed. Try again.");
      },
      agentMark(id, name) { return Model.agentMark(id, name || id); },
      agentName(id) {
        const found = this.agents.find((agent) => agent.id === id);
        return found ? found.name : id;
      },
      agentPhrase(agent) {
        if (!agent) return "";
        if (agent.mode === "unsupported") return "Can’t be set per project";
        if (agent.status === "blocked") return agent.reason || "This agent can’t be changed here.";
        if (agent.mode === "write") return "Sneck changes this for you";
        if (agent.mode === "launch") return "You start it with one command";
        if (agent.mode === "manual") return "You paste one setting";
        return "Unknown";
      },
      isGlobalNote(note) {
        const text = String(note || "");
        return text === "Skills that come from Claude Code plugins are not affected." ||
          /^Start .*session/.test(text) || /^Start Codex with the command/.test(text);
      },
      previewNotes(agent) {
        return (agent && agent.notes || []).filter((note) => !this.isGlobalNote(note))
          .map((note) => agent.past ? String(note).replace(/This project will turn it on\./g, "This project turned it on.") : note);
      },
      agentNotes(agent) { return this.previewNotes(agent); },
      diffNote(agent) {
        const note = String((agent && agent.diff_note) || "");
        if (note === "Full diff suppressed because changed lines may contain unrelated settings.") {
          return "The full change isn’t shown because those lines may hold other settings.";
        }
        return note;
      },
      matchesChoice(agent) {
        return !(agent && Array.isArray(agent.still_off) && agent.still_off.length);
      },
      groupMatchLine(group) {
        const names = ((group && group.agents) || []).filter((agent) => this.matchesChoice(agent))
          .map((agent) => agent.name);
        return names.length ? `${joinNames(names)} already ${names.length === 1 ? "matches" : "match"} this choice.` : "";
      },
      groupDetailAgents(group) {
        const list = (group && group.agents) || [];
        if (!group || group.key !== "same") return list;
        return list.filter((agent) => !this.matchesChoice(agent));
      },
      diffRows(diff) {
        return String(diff || "").split("\n").filter((line) =>
          !line.startsWith("--- ") && !line.startsWith("+++ ") && !line.startsWith("@@"))
          .map((line, index) => ({
            key: index, text: line || " ",
            tone: line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "meta",
          }));
      },
      projectOptionLabel(project) {
        const reason = project.status !== "ok" && project.reason ? ` (${project.reason})` : "";
        return `${project.name} — ${project.path}${reason}`;
      },
      initialProject() {
        const showing = this.projects.find((row) => row.showing);
        if (showing) return showing.path;
        const ok = this.projects.find((row) => row.status === "ok");
        return (ok || this.projects[0]).path;
      },
      async loadInitial() {
        if (!this.alive || this.started || !this.trackingReady) return;
        this.started = true;
        const gen = ++this.listGen;
        this.listLoading = true; this.listError = ""; this.listLoaded = false;
        try {
          const payload = await Domain.api("/api/project-skills");
          if (!this.alive || gen !== this.listGen) return;
          this.projects = Array.isArray(payload && payload.projects) ? payload.projects : [];
          this.listLoading = false; this.listLoaded = true;
          if (!this.projects.length) {
            this.project = ""; this.data = null; this.live = "No project folders are listed yet.";
            return;
          }
          const keep = this.project && this.projects.some((row) => row.path === this.project) ? this.project : this.initialProject();
          await this.selectProject(keep);
        } catch (error) {
          if (!this.alive || gen !== this.listGen) return;
          this.listLoading = false; this.listLoaded = true;
          this.listError = this.friendly(error && error.message || "Sneck could not read project folders.");
          this.live = this.listError;
        }
      },
      async retryList() {
        if (this.listLoading) return;
        this.started = false;
        await this.loadInitial();
      },
      async retryProject() {
        if (this.project) await this.selectProject(this.project);
      },
      async selectProject(path, options = {}) {
        if (!this.alive || !path) return false;
        const preserve = options.preserve || null;
        const keepNotice = !!options.keepNotice;
        const stayStep = !!options.stayStep;
        this.project = path;
        this.previewing = false;
        if (!stayStep) {
          this.step = "form";
          this.preview = null; this.previewed = null; this.applied = null; this.pausePlan = null;
          this.previewError = ""; this.applyError = ""; this.undoError = ""; this.pauseError = "";
        }
        if (!keepNotice) { this.notice = ""; this.noticeError = false; this.undoOutcome = null; }
        this.profileName = ""; this.copied = ""; this.copyFailed = ""; this.agentsOpen = false;
        this.openDetails = {}; this.nameLimits = {};
        const gen = ++this.loadGen;
        this.previewGen++; this.applyGen++;
        this.loading = true; this.loadError = ""; this.data = null;
        try {
          const payload = await Domain.api("/api/project-skills?project=" + encodeURIComponent(path));
          if (!this.alive || gen !== this.loadGen || this.project !== path) return false;
          this.data = payload;
          if (Array.isArray(payload && payload.projects)) this.projects = payload.projects;
          this.loading = false; this.loadError = "";
          const choice = {};
          for (const agent of this.agents) {
            if (preserve && Object.prototype.hasOwnProperty.call(preserve.agentChoice || {}, agent.id)) {
              choice[agent.id] = !!preserve.agentChoice[agent.id];
            } else {
              choice[agent.id] = !!agent.selected && agent.mode !== "unsupported";
            }
          }
          this.agentChoice = choice;
          if (preserve) {
            this.kept = new Set(preserve.keep || []);
          } else {
            const selected = new Set(this.selectedAgentIds);
            this.kept = new Set(this.skills.filter((skill) =>
              Array.isArray(skill.on) && skill.on.some((id) => selected.has(id))).map((skill) => skill.name));
          }
          this.query = ""; this.limit = PAGE_SIZE;
          const name = (this.projectRow && this.projectRow.name) || path;
          this.live = this.skills.length
            ? `Read ${this.skills.length} ${this.skills.length === 1 ? "skill" : "skills"} for ${name}. ${this.countLabel}.`
            : `Read ${name}. No skills found in this project.`;
          return true;
        } catch (error) {
          if (!this.alive || gen !== this.loadGen) return false;
          this.loading = false;
          this.data = null;
          this.loadError = this.friendly(error && error.message || "Sneck could not read this project.");
          this.live = this.loadError;
          return false;
        }
      },
      onProjectChange(event) {
        const path = event && event.target ? event.target.value : "";
        if (path && path !== this.project) this.selectProject(path);
      },
      setQuery(value) {
        this.query = String(value || "");
        this.limit = PAGE_SIZE;
      },
      showMoreSkills() { this.limit += PAGE_SIZE; },
      keptSkill(name) { return this.kept.has(name); },
      toggleSkill(name, checked) {
        const next = new Set(this.kept);
        if (checked) next.add(name); else next.delete(name);
        this.kept = next;
      },
      keepAll() { this.kept = new Set(this.skills.map((skill) => skill.name)); },
      keepNone() { this.kept = new Set(); },
      toggleAgent(id, checked) { this.agentChoice = { ...this.agentChoice, [id]: !!checked }; },
      pickProfile(value) {
        this.profileName = String(value || "");
        if (this.profileName) this.applyProfile();
      },
      applyProfile() {
        const name = this.profileName;
        this.profileName = "";
        const profile = this.catalog && this.catalog.profiles && this.catalog.profiles[name];
        if (!profile) return;
        const available = new Set(this.skills.map((skill) => skill.name));
        const names = (Array.isArray(profile.skills) ? profile.skills : []).filter((skill) => available.has(skill));
        this.kept = new Set(names);
        this.live = `Kept ${names.length} ${names.length === 1 ? "skill" : "skills"} from the profile ${name}.`;
      },
      async requestPreview(options = {}) {
        if (this.previewing || this.applying || this.undoing) return false;
        if (this.previewDisabledReason) return false;
        const project = this.project;
        const keep = [...this.kept].sort();
        const agents = this.selectedAgentIds.slice();
        if (!project || !agents.length) return false;
        const gen = ++this.previewGen;
        this.previewing = true;
        this.previewError = ""; this.applyError = "";
        if (!options.keepNotice) { this.notice = ""; this.noticeError = false; this.undoOutcome = null; }
        this.copied = ""; this.copyFailed = "";
        try {
          const result = await Domain.post("/api/project-skills/preview", { project, keep, agents });
          if (!this.alive || gen !== this.previewGen || this.project !== project) return false;
          this.preview = result; this.pausePlan = null;
          this.previewed = { project, keep, agents };
          this.step = "preview";
          this.previewing = false;
          this.openDetails = {}; this.nameLimits = {};
          this.live = (options.keepNotice && this.notice ? this.notice + " " : "") + this.previewLive();
          this.$nextTick(() => { this.focusStepHeading("previewHeading"); });
          return true;
        } catch (error) {
          if (!this.alive || gen !== this.previewGen) return false;
          this.previewing = false;
          this.previewError = this.friendly(error && error.message || "Sneck could not check these changes.");
          this.live = this.previewError;
          return false;
        }
      },
      async requestPause(options = {}) {
        if (this.previewing || this.applying || this.undoing || this.pauseDisabledReason) return false;
        const project = this.project;
        const agents = this.selectedAgentIds.slice();
        if (!project || !agents.length) return false;
        const gen = ++this.previewGen;
        this.previewing = true;
        this.pauseError = ""; this.previewError = ""; this.applyError = "";
        if (!options.keepNotice) { this.notice = ""; this.noticeError = false; this.undoOutcome = null; }
        this.copied = ""; this.copyFailed = "";
        try {
          const result = await Domain.post("/api/pause/preview", { project, agents });
          if (!this.alive || gen !== this.previewGen || this.project !== project) return false;
          this.preview = result; this.pausePlan = result;
          this.previewed = { project, keep: [], agents };
          this.step = "preview";
          this.previewing = false;
          this.openDetails = {}; this.nameLimits = {};
          this.live = result.pause.message;
          this.$nextTick(() => { this.focusStepHeading("previewHeading"); });
          return true;
        } catch (error) {
          if (!this.alive || gen !== this.previewGen) return false;
          this.previewing = false;
          this.pauseError = this.friendly(error && error.message || "Sneck could not check this pause.");
          this.live = this.pauseError;
          return false;
        }
      },
      previewLive() {
        const parts = [];
        for (const group of this.previewGroups) {
          if (!group.agents.length) continue;
          parts.push(`${group.title}: ${group.agents.map((agent) => agent.name).join(", ")}`);
        }
        const missing = this.previewMissing.length ? ` Not available to change: ${this.previewMissing.join(", ")}.` : "";
        return "Preview ready. " + parts.join(". ") + "." + missing;
      },
      async applyPreview() {
        if (this.applying || this.previewing || this.undoing || !this.preview || !this.previewed || !this.applyLabel) return;
        const project = this.previewed.project;
        const pausing = !!this.pausePlan;
        const gen = ++this.applyGen;
        this.applying = true; this.applyError = "";
        this.notice = ""; this.noticeError = false; this.undoOutcome = null;
        try {
          const result = pausing
            ? await Domain.post("/api/pause/apply", {
              project, agents: this.previewed.agents, plan_id: this.preview.plan_id,
            })
            : await Domain.post("/api/project-skills/apply", {
              project, keep: this.previewed.keep, agents: this.previewed.agents, plan_id: this.preview.plan_id,
            });
          if (!this.alive || gen !== this.applyGen || this.project !== project) return;
          this.applying = false;
          this.applied = result;
          this.step = "applied";
          this.live = this.appliedLive(result);
          this.$nextTick(() => { this.$refs.appliedHeading?.focus?.(); this.$refs.pause?.load?.(); });
        } catch (error) {
          if (!this.alive || gen !== this.applyGen || this.project !== project) return;
          this.applying = false;
          if (pausing && error && error.code === "stale_plan") {
            this.notice = "Something changed since the preview. Here is a new one."; this.noticeError = false;
            this.preview = null; this.previewed = null; this.pausePlan = null;
            await this.requestPause({ keepNotice: true });
            return;
          }
          await this.handleApplyFailure(error, project);
        }
      },
      appliedLive(result) {
        if (!result || result.status === "no-change") return "Nothing was changed.";
        if (result.status === "paused") return result.message || "Skills paused.";
        const states = new Map((result.agents || []).map((row) => [row.id, row.state]));
        const changed = (this.preview && this.preview.agents || []).filter((agent) => states.get(agent.id) === "changed").map((agent) => agent.name);
        const need = (this.preview && this.preview.agents || []).filter((agent) => {
          const state = states.get(agent.id);
          return state === "manual-step" || state === "blocked";
        }).map((agent) => agent.name);
        const parts = [changed.length ? `Changed ${changed.join(", ")}.` : "Nothing was changed."];
        if (need.length) parts.push(`Still needs you: ${need.join(", ")}.`);
        return parts.join(" ");
      },
      async handleApplyFailure(error, project) {
        if (error && error.code === "stale_plan") {
          await this.handleStalePlan(project);
          return;
        }
        const keep = new Set(this.kept);
        const agentChoice = { ...this.agentChoice };
        let message = this.friendly(error && error.message || "Sneck could not apply this change.");
        if (!error || !error.status) {
          message = "Sneck could not confirm whether the change was made. Reading the files again.";
        } else if (error.code === "apply_failed" && !/could not restore/i.test(String(error.message || ""))) {
          message += " Nothing else was changed. Preview again to retry.";
        }
        this.step = "form";
        this.preview = null; this.previewed = null; this.pausePlan = null; this.applyError = ""; this.undoOutcome = null;
        this.noticeError = true;
        this.notice = message; this.live = message;
        const loaded = await this.selectProject(project, {
          preserve: { keep, agentChoice }, keepNotice: true,
        });
        if (!this.alive || this.project !== project) return;
        this.step = "form";
        this.notice = message; this.live = message;
        if (!loaded && this.loadError) {
          this.notice = message + " " + this.loadError;
          this.live = this.notice;
        }
      },
      async handleStalePlan(project) {
        const keep = new Set(this.kept);
        const agentChoice = { ...this.agentChoice };
        const message = "Something changed since the preview. Here is a new one.";
        this.noticeError = false;
        this.notice = message; this.live = message;
        this.preview = null; this.previewed = null;
        const loaded = await this.selectProject(project, {
          preserve: { keep, agentChoice }, keepNotice: true, stayStep: true,
        });
        if (!this.alive || this.project !== project) return;
        if (!loaded) {
          this.step = "form";
          this.previewError = this.friendly(this.loadError || "Sneck could not read this project again.");
          return;
        }
        if (this.previewDisabledReason) {
          this.step = "form";
          this.notice = message + " " + this.previewDisabledReason;
          this.live = this.notice;
          return;
        }
        const ok = await this.requestPreview({ keepNotice: true });
        if (!this.alive || this.project !== project) return;
        if (!ok) {
          this.step = "form";
          this.notice = "Something changed since the preview.";
          this.noticeError = false;
          this.live = this.previewError || this.notice;
        }
      },
      async undoChange(changeId) {
        if (this.undoing || this.applying || this.previewing || !changeId) return;
        const project = this.project;
        const gen = ++this.undoGen;
        this.undoing = true; this.undoError = "";
        try {
          const result = await Domain.post("/api/project-skills/undo", { project, change_id: changeId });
          if (!this.alive || gen !== this.undoGen || this.project !== project) return;
          this.undoing = false;
          this.step = "form"; this.preview = null; this.previewed = null; this.applied = null;
          this.notice = ""; this.noticeError = false; this.applyError = ""; this.undoError = "";
          this.undoOutcome = result;
          await this.selectProject(project, { keepNotice: true });
          if (!this.alive || this.project !== project) return;
          this.undoOutcome = result;
          this.live = "Undo finished. " + this.undoOutcomeText;
          this.$nextTick(() => {
            (this.$refs.undoNotice || this.$refs.noticeBlock)?.focus?.();
          });
        } catch (error) {
          if (!this.alive || gen !== this.undoGen) return;
          this.undoing = false;
          if (!error || !error.status) {
            const keep = new Set(this.kept);
            const agentChoice = { ...this.agentChoice };
            const message = "Sneck does not know whether the undo happened. Reading the files again.";
            this.step = "form";
            this.preview = null; this.previewed = null; this.applied = null;
            this.applyError = ""; this.undoError = ""; this.notice = ""; this.noticeError = false;
            this.undoOutcome = null;
            const loaded = await this.selectProject(project, {
              preserve: { keep, agentChoice }, keepNotice: true,
            });
            if (!this.alive || gen !== this.undoGen || this.project !== project) return;
            this.undoError = loaded ? message : message + " " + (this.loadError || "");
            this.live = message;
            return;
          }
          this.undoError = this.friendly(error && error.message || "Sneck could not undo this change.");
          this.live = this.undoError;
        }
      },
      async backToChoosing() {
        if (this.applying || this.undoing) return;
        if (this.step === "applied") {
          const project = this.project;
          await this.selectProject(project);
          if (!this.alive) return;
          this.$nextTick(() => { this.$refs.previewButton?.focus?.(); });
          return;
        }
        this.step = "form"; this.preview = null; this.previewed = null; this.pausePlan = null;
        this.previewError = ""; this.applyError = ""; this.pauseError = "";
        this.notice = ""; this.noticeError = false;
        this.$nextTick(() => { this.$refs.previewButton?.focus?.(); });
      },
      async onResumed(info) {
        const project = this.project;
        const message = (info && info.message) || "Your skills are back on.";
        await this.selectProject(project, { keepNotice: true });
        if (!this.alive || this.project !== project) return;
        this.notice = message; this.noticeError = false; this.live = message;
      },
      changeNumbers(agent, past) {
        if (agent && agent.applyState === "blocked") return "Not changed";
        const off = Array.isArray(agent.turn_off) ? agent.turn_off.length : 0;
        const on = Array.isArray(agent.turn_on) ? agent.turn_on.length : 0;
        if (off && on) return `${past ? "Turned off" : "Turns off"} ${this.fmtNumber(off)} · ${past ? "turned back on" : "turns back on"} ${this.fmtNumber(on)}`;
        if (off) return `${past ? "Turned off" : "Turns off"} ${this.fmtNumber(off)}`;
        if (on) return `${past ? "Turned back on" : "Turns back on"} ${this.fmtNumber(on)}`;
        if (agent.status === "blocked") return "Can’t change here";
        return "Nothing to change";
      },
      codeNote(agent) {
        const file = agent.file || "the settings file";
        if (agent.command) return `Start ${agent.name} with this command in this project.`;
        if (agent.mode === "write") return `Sneck can’t change ${file}. Merge this into the file by hand.`;
        return `Paste this into ${file} and keep the settings already there.`;
      },
      snippetNote(agent) { return this.codeNote(agent); },
      copyKey(agent) { return (agent.command ? "cmd-" : "snippet-") + agent.id; },
      copyTextValue(agent) { return String(agent.command || agent.snippet || ""); },
      copyByteLength(text) {
        const value = String(text || "");
        if (typeof TextEncoder !== "undefined") return new TextEncoder().encode(value).length;
        return value.length;
      },
      commandIsLong(agent) {
        const text = String(agent && (agent.command || agent.snippet) || "");
        return text.length > 600 || text.split("\n").length > 8;
      },
      commandShown(agent) {
        const text = String(agent && (agent.command || agent.snippet) || "");
        if (!this.commandIsLong(agent)) return text;
        const lines = text.split("\n").slice(0, 8).join("\n");
        const kept = lines.length > 700 ? lines.slice(0, 700) : lines;
        return kept.replace(/\s+$/, "") + "\n…";
      },
      codeDisplay(agent) {
        return this.copyFailed === this.copyKey(agent) ? this.copyTextValue(agent) : this.commandShown(agent);
      },
      copyButtonLabel(key, agent, kind) {
        if (this.copied === key) return "Copied";
        if (!this.commandIsLong(agent)) return "Copy";
        const kb = Math.max(1, Math.ceil(this.copyByteLength(this.copyTextValue(agent)) / 1024));
        return `Copy the whole ${kind === "snippet" ? "setting" : "command"} (${kb} KB)`;
      },
      toggleDetails(id, event) {
        const open = !!(event && event.target && event.target.open);
        this.openDetails = { ...this.openDetails, [id]: open };
      },
      namesText(agentId, kind, names) {
        const list = Array.isArray(names) ? names : [];
        const key = agentId + ":" + kind;
        const limit = this.nameLimits[key] || NAMES_PAGE;
        return joinQuoted(list.slice(0, limit));
      },
      nameMore(agentId, kind, names) {
        const list = Array.isArray(names) ? names : [];
        const limit = this.nameLimits[agentId + ":" + kind] || NAMES_PAGE;
        return Math.max(0, list.length - limit);
      },
      showMoreNames(agentId, kind) {
        const key = agentId + ":" + kind;
        const limit = this.nameLimits[key] || NAMES_PAGE;
        this.nameLimits = { ...this.nameLimits, [key]: limit + NAMES_PAGE };
      },
      async copyText(key, text) {
        try {
          if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error("Clipboard unavailable.");
          await navigator.clipboard.writeText(String(text || ""));
          this.copied = key;
          this.copyFailed = "";
          this.live = "Copied to the clipboard.";
        } catch (_) {
          this.copied = "";
          this.copyFailed = key;
          this.live = "Could not copy. Select the text and copy it.";
        }
      },
      focusStepHeading(name) {
        const el = this.$refs[name];
        if (!el) return;
        el.focus?.({ preventScroll: true });
        if (typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "start" });
      },
      updateBarStuck() {
        if (typeof window === "undefined") { this.barStuck = false; return; }
        const bar = this.$refs.bar, end = this.$refs.barEnd;
        if (!bar || !end || typeof bar.getBoundingClientRect !== "function") { this.barStuck = false; return; }
        const stuck = end.getBoundingClientRect().top - bar.getBoundingClientRect().bottom > 2;
        if (stuck !== this.barStuck) this.barStuck = stuck;
      },
      keepFocusClear(event) {
        if (this.pointerFocus) return;
        const bar = this.$refs.bar;
        const target = event && event.target;
        if (!bar || !target || typeof bar.getBoundingClientRect !== "function" ||
            typeof target.getBoundingClientRect !== "function") return;
        const box = target.getBoundingClientRect();
        const barBox = bar.getBoundingClientRect();
        if (box.bottom > barBox.top && box.top < barBox.bottom && typeof window !== "undefined" &&
            typeof window.scrollBy === "function") {
          window.scrollBy(0, box.bottom - barBox.top + 12);
        }
      },
    },
    template: `
    <section class="page jf-project-skills" :aria-busy="busy ? 'true' : null">
      <div class="ps-wrap" @focusin="keepFocusClear" @pointerdown="pointerFocus = true" @pointerup="pointerFocus = false" @pointercancel="pointerFocus = false">
        <h1 id="h1" tabindex="-1" class="h1">Choose skills for a project</h1>
        <p class="lede">Pick the skills this project needs. Sneck turns the others off in this project only. Your skill files and other projects stay as they are.</p>
        <p class="sr-only" role="status" aria-live="polite">{{ live }}</p>

        <template v-if="!trackingReady && !trackingError">
          <p class="ps-loading-note" role="status">Reading tool group settings…</p>
        </template>
        <template v-else-if="trackingError">
          <div class="state-note err" role="alert">
            {{ trackingError }}
            <button type="button" class="sm-btn" @click="$emit('retry-tracking')">Try again</button>
          </div>
        </template>
        <template v-else-if="offGroup">
          <h2 class="ps-off-title">{{ offGroup.name }} is switched off</h2>
          <p class="ps-hint">Project skills belongs to {{ offGroup.name }}, which is switched off in What to track. Turning it on brings back the other tools in the group and their settings, which are kept.</p>
          <div class="ps-actions">
            <button type="button" class="sm-btn sm-btn--accent" @click="$emit('tool-group', offGroup.key, true)">Turn it on</button>
            <a class="sm-btn" href="#/settings/tracking">Open What to track</a>
          </div>
        </template>
        <template v-else>
          <template v-if="listError">
            <div class="state-note err" role="alert">
              {{ listError }}
              <button type="button" class="sm-btn" @click="retryList">Try again</button>
            </div>
          </template>
          <template v-else-if="listLoading || (!listLoaded && !projects.length)">
            <div class="ps-skeleton" aria-busy="true">
              <div class="skeleton ps-sk-line"></div>
              <div class="skeleton ps-sk-block"></div>
            </div>
          </template>
          <template v-else-if="!projects.length">
            <div class="ps-empty">
              <h2 class="ps-h2">No project folders yet</h2>
              <p class="ps-hint">Add a project folder to choose which skills it uses.</p>
              <a class="sm-btn sm-btn--accent" href="#/settings/tracking/add-project">Add a project folder</a>
            </div>
          </template>
          <template v-else>
            <div class="ps-project-row">
              <label class="ps-label" for="ps-project">Project</label>
              <select id="ps-project" class="field ps-project-select" :value="project" :disabled="projectSelectDisabled" @change="onProjectChange($event)">
                <option v-for="row in projects" :key="row.path" :value="row.path">{{ projectOptionLabel(row) }}</option>
              </select>
              <a class="ps-add-link" href="#/settings/tracking/add-project">Add a project folder</a>
              <a class="ps-add-link pk-link" href="#/advanced/problem-skill">Something is making my agent worse</a>
            </div>

            <jf-problem-notice v-if="data && !loading"></jf-problem-notice>
            <jf-pause-banner v-if="data && !loading" ref="pause" :project="project" :locale="locale" @resumed="onResumed"></jf-pause-banner>
            <p v-if="notice && step === 'form'" ref="noticeBlock" tabindex="-1" :class="noticeError ? 'state-note err' : 'ps-notice'" :role="noticeError ? 'alert' : 'status'">{{ notice }}</p>
            <div v-if="undoOutcome" ref="undoNotice" tabindex="-1" class="ps-notice" role="status">
              <strong>Undo:</strong> {{ undoOutcomeText }}
              <ul v-if="undoOutcome.agents && undoOutcome.agents.some(a => a.reason)" class="ps-undo-agents">
                <li v-for="agent in undoOutcome.agents.filter(a => a.reason)" :key="agent.id">{{ agent.name }}: {{ agent.reason }}</li>
              </ul>
            </div>

            <template v-if="loading">
              <div class="ps-skeleton" aria-busy="true">
                <p class="sr-only" role="status">Reading skills for this project…</p>
                <div class="skeleton ps-sk-line"></div>
                <div class="skeleton ps-sk-block"></div>
                <div class="skeleton ps-sk-list"></div>
              </div>
            </template>
            <template v-else-if="loadError">
              <div class="state-note err" role="alert">
                {{ loadError }}
                <button type="button" class="sm-btn" @click="retryProject">Try again</button>
              </div>
            </template>
            <template v-else-if="projectUnusable">
              <div class="ps-unusable">
                <h2 class="ps-h2">This project can’t be used</h2>
                <p>{{ projectReason }}</p>
                <p class="ps-hint">Change project folders in <a href="#/settings/tracking">What to track</a>.</p>
              </div>
            </template>
            <template v-else-if="data">
              <p v-if="writeReason" class="ps-notice ps-notice--warn" role="status">{{ writeReason }}</p>
              <p v-if="lastChange && step === 'form'" class="ps-last">
                <span>{{ lastChangeLine }}</span>
                <button v-if="lastChange.can_undo" type="button" class="sm-btn ps-undo" :disabled="undoing" @click="undoChange(lastChange.id)">{{ undoing ? 'Undoing…' : 'Undo' }}</button>
              </p>
              <p v-if="undoError && step === 'form'" class="state-note err" role="alert">{{ undoError }}</p>

              <template v-if="showForm">
                <section class="ps-pause" aria-labelledby="ps-pause-title">
                  <div class="ps-pause-text">
                    <h2 id="ps-pause-title" class="ps-h2">Pause all skills</h2>
                    <p class="ps-hint">Is it your skills or the agent? Turn every skill off for a moment, then resume to get them back exactly as they were.</p>
                    <p v-if="pauseDisabledReason" id="ps-pause-reason" class="ps-hint">{{ pauseDisabledReason }}</p>
                  </div>
                  <button type="button" class="sm-btn ps-pause-btn" :disabled="!!pauseDisabledReason || previewing || applying || undoing" :aria-describedby="pauseDisabledReason ? 'ps-pause-reason' : null" @click="requestPause()">{{ previewing ? 'Checking…' : 'Pause all skills' }}</button>
                  <div v-if="pauseError" class="state-note err ps-pause-error" role="alert">
                    {{ pauseError }}
                    <button type="button" class="sm-btn" @click="requestPause()">Try again</button>
                  </div>
                </section>
                <div class="ps-layout">
                  <aside class="ps-agents" aria-labelledby="ps-agents-title">
                    <button type="button" class="ps-agents-toggle" :aria-expanded="agentsOpen ? 'true' : 'false'" aria-controls="ps-agents-panel" @click="agentsOpen = !agentsOpen">
                      <span class="ps-agents-summary">{{ selectedAgentSummary }}</span>
                      <span class="ps-agents-change">Change</span>
                    </button>
                    <div id="ps-agents-panel" class="ps-agents-panel" :class="{ 'is-open': agentsOpen }">
                      <h2 id="ps-agents-title" class="ps-h2">Agents</h2>
                      <p class="ps-hint">Choose which agents Sneck should change for this project.</p>
                      <ul v-if="controllableAgents.length" class="ps-agents-list">
                        <li v-for="agent in controllableAgents" :key="agent.id" class="ps-agent">
                          <label class="ps-agent-main">
                            <input type="checkbox" class="sm-check" :checked="!!agentChoice[agent.id]" :disabled="busy" @change="toggleAgent(agent.id, $event.target.checked)">
                            <span class="ps-agent-ico sm-ag" :data-a="agentMark(agent.id, agent.name).mark" aria-hidden="true">{{ agentMark(agent.id, agent.name).initials }}</span>
                            <span class="ps-agent-text"><strong>{{ agent.name }}</strong><span class="ps-agent-phrase">{{ agentPhrase(agent) }}</span></span>
                          </label>
                        </li>
                      </ul>
                      <p v-else class="ps-empty-line">No agents are tracked. <a href="#/settings/tracking">Choose agents in What to track</a>.</p>
                      <p v-if="unsupportedLine" class="ps-unsupported">{{ unsupportedLine }}</p>
                      <p v-if="pluginNote" class="ps-plugin-note">{{ pluginNote }}</p>
                    </div>
                  </aside>
                  <div class="ps-main">
                    <section class="ps-section" aria-labelledby="ps-skills-title">
                      <div class="ps-skills-head">
                        <h2 id="ps-skills-title" class="ps-h2">Skills to keep</h2>
                        <span class="ps-count" aria-live="polite">{{ countLabel }}</span>
                      </div>
                      <div class="ps-tools">
                        <div class="ps-search-wrap">
                          <label class="sr-only" for="ps-skill-search">Search skills</label>
                          <input id="ps-skill-search" class="field ps-search" type="search" :value="query" placeholder="Search by name or what it does" autocomplete="off" @input="setQuery($event.target.value)">
                        </div>
                        <div class="ps-actions">
                          <button type="button" class="sm-btn" :disabled="!skills.length || busy" @click="keepAll">Keep all</button>
                          <button type="button" class="sm-btn" :disabled="!skills.length || busy" @click="keepNone">Keep none</button>
                        </div>
                        <label v-if="profileOptions.length" class="ps-profile">
                          <span>Start from a profile</span>
                          <select class="field ps-profile-select" :value="profileName" :disabled="busy" @change="pickProfile($event.target.value)">
                            <option value="">Choose a profile</option>
                            <option v-for="profile in profileOptions" :key="profile.name" :value="profile.name">{{ profile.name }} ({{ profile.count }})</option>
                          </select>
                        </label>
                      </div>
                      <div v-if="skills.length" class="ps-skill-list">
                        <p v-if="!filteredSkills.length" class="ps-empty-line">No skills match “{{ query }}”. <button type="button" class="ps-linkbtn" @click="setQuery('')">Clear search</button></p>
                        <template v-else>
                          <fieldset class="ps-skills-fieldset">
                            <legend class="sr-only">Skills to keep in this project</legend>
                            <ul class="ps-skills">
                              <li v-for="skill in visibleSkills" :key="skill.name" class="ps-skill">
                                <label class="ps-skill-label">
                                  <input type="checkbox" class="sm-check" :checked="keptSkill(skill.name)" :disabled="busy" :aria-label="'Keep ' + skill.name" @change="toggleSkill(skill.name, $event.target.checked)">
                                  <span class="ps-skill-body">
                                    <span class="ps-skill-name">{{ skill.name }}</span>
                                    <span class="ps-skill-desc" :title="skill.description || ''">{{ skill.description || 'No description.' }}</span>
                                  </span>
                                  <span class="ps-skill-agents">
                                    <span v-for="id in skill.agents" :key="id" class="ps-skill-agent sm-ag" :data-a="agentMark(id, agentName(id)).mark" role="img" :aria-label="agentName(id)">{{ agentMark(id, agentName(id)).initials }}</span>
                                  </span>
                                </label>
                              </li>
                            </ul>
                          </fieldset>
                          <p v-if="remainingSkills" class="ps-more-list">
                            <button type="button" class="sm-btn" @click="showMoreSkills">Show 100 more skills</button>
                            <span class="sm-hint">{{ shownCountLabel }}</span>
                          </p>
                          <p v-else-if="filteredSkills.length > 20" class="ps-shown-count sm-hint">{{ shownCountLabel }}</p>
                        </template>
                      </div>
                      <div v-else class="ps-empty-skills">
                        <p>No skills found for this project.</p>
                        <p class="ps-hint">Skills live in the project’s agent skill folders. Add one there, then come back.</p>
                      </div>
                      <div v-if="notControllable.length" class="ps-nc">
                        <h3 class="ps-h3">Skills Sneck can’t change</h3>
                        <ul class="ps-nc-list">
                          <li v-for="row in notControllable" :key="row.name + ':' + row.reason">
                            <span class="ps-nc-name">{{ row.name }}</span>
                            <span class="ps-nc-agents">
                              <span v-for="id in row.agents" :key="id" class="ps-skill-agent sm-ag" :data-a="agentMark(id, agentName(id)).mark" role="img" :aria-label="agentName(id)">{{ agentMark(id, agentName(id)).initials }}</span>
                            </span>
                            <span class="ps-nc-reason">{{ row.reason }}</span>
                          </li>
                        </ul>
                      </div>
                    </section>
                  </div>
                </div>

                <div ref="bar" class="ps-bar" :class="{ 'is-stuck': barStuck }">
                  <div class="ps-bar-text">
                    <p class="ps-bar-count">{{ barCountLine }}</p>
                    <p v-if="previewDisabledReason" id="ps-preview-reason" class="ps-bar-reason">{{ previewDisabledReason }}</p>
                  </div>
                  <button ref="previewButton" type="button" class="sm-btn sm-btn--accent ps-preview-btn" :disabled="!!previewDisabledReason || previewing || applying" :aria-describedby="previewDisabledReason ? 'ps-preview-reason' : null" @click="requestPreview">{{ previewing ? 'Checking…' : 'Preview changes' }}</button>
                </div>
                <div ref="barEnd" class="ps-bar-end" aria-hidden="true"></div>
                <div v-if="previewError" class="state-note err" role="alert">
                  {{ previewError }}
                  <button type="button" class="sm-btn" @click="requestPreview">Try again</button>
                </div>
              </template>

              <template v-else-if="step === 'preview'">
                <h2 ref="previewHeading" id="ps-preview-title" tabindex="-1" class="ps-step-title">{{ pausePlan ? 'Pause all skills' : 'Preview' }}</h2>
                <p v-if="notice" :class="noticeError ? 'state-note err' : 'ps-notice'" :role="noticeError ? 'alert' : 'status'">{{ notice }}</p>
                <div v-if="applyError" class="state-note err" role="alert">
                  {{ applyError }}
                  <button v-if="lastChange && lastChange.can_undo" type="button" class="sm-btn" :disabled="undoing" @click="undoChange(lastChange.id)">Undo</button>
                </div>
                <template v-if="previewing && !preview">
                  <p class="ps-loading-note" role="status">Checking the new preview…</p>
                </template>
                <template v-else-if="preview">
                  <p v-if="pausePlan" class="ps-notice ps-pause-line" :class="{ 'ps-notice--warn': !pausePlan.pause.ready }" role="status">{{ pausePlan.pause.message }}</p>
                  <div v-if="pauseNotPaused.length" class="ps-notice ps-pause-not" role="status">
                    <strong>Not paused</strong>
                    <ul class="ps-notes"><li v-for="item in pauseNotPaused" :key="item.id">{{ item.reason }}</li></ul>
                  </div>
                  <p v-if="zeroKeepSentence && !pausePlan" class="ps-notice ps-notice--warn" role="status">{{ zeroKeepSentence }}</p>
                  <p v-if="previewMissingText" class="ps-notice ps-notice--warn">{{ previewMissingText }}</p>
                  <p v-if="!pausePlan && !preview.changes && !previewMissing.length && !previewHasAction" class="ps-hint">Nothing to change for the chosen agents and skills.</p>
                  <p v-if="pluginNote && !pausePlan" class="ps-plugin-note">{{ pluginNote }}</p>
                  <p v-if="preview && preview.changes" class="ps-session-note">After applying, start a new session in each agent to see the change.</p>
                  <div class="ps-groups">
                    <section v-for="group in previewGroups" :key="group.key" v-show="group.agents.length" class="ps-group" :aria-labelledby="'ps-pg-' + group.key">
                      <h3 :id="'ps-pg-' + group.key" class="ps-group-title">
                        <ic :name="group.icon"></ic>
                        <span>{{ group.title }}</span>
                        <span class="ps-group-count">{{ group.agents.length === 1 ? '1 agent' : group.agents.length + ' agents' }}</span>
                      </h3>
                      <p v-if="group.key === 'same' && groupMatchLine(group)" class="ps-same-line">{{ groupMatchLine(group) }}</p>
                      <template v-if="groupDetailAgents(group).length">${AGENT_PLAN}</template>
                    </section>
                  </div>
                  <div class="ps-foot">
                    <div class="ps-foot-actions">
                      <button v-if="applyLabel" ref="applyButton" type="button" class="sm-btn sm-btn--accent" :disabled="applying" @click="applyPreview">{{ applying ? 'Applying…' : applyLabel }}</button>
                      <button type="button" class="sm-btn" :disabled="applying" @click="backToChoosing">Back to choosing</button>
                    </div>
                    <p v-if="applyUnavailableReason" class="ps-hint">{{ applyUnavailableReason }}</p>
                  </div>
                </template>
              </template>

              <template v-else-if="step === 'applied' && applied">
                <div class="ps-step-head">
                  <h2 ref="appliedHeading" id="ps-applied-title" tabindex="-1" class="ps-step-title">{{ appliedHeadline }}</h2>
                  <div class="ps-foot-actions">
                    <button v-if="applied.change_id && applied.status === 'applied'" type="button" class="sm-btn" :disabled="undoing" @click="undoChange(applied.change_id)"><ic name="undo"></ic>{{ undoing ? 'Undoing…' : 'Undo' }}</button>
                    <button type="button" class="sm-btn" :disabled="undoing" @click="backToChoosing">Back to choosing</button>
                  </div>
                </div>
                <p class="ps-answer">{{ appliedAnswer }}</p>
                <div v-if="undoError" class="state-note err" role="alert">{{ undoError }}</div>
                <p v-if="pluginNote && applied.status !== 'paused'" class="ps-plugin-note">{{ pluginNote }}</p>
                <p v-if="applied.status === 'paused'" class="ps-hint">Use Resume above to turn them back on exactly as they were. Plugin skills are not affected.</p>
                <div class="ps-groups">
                  <section v-for="group in appliedGroups" :key="group.key" v-show="group.agents.length" class="ps-group" :aria-labelledby="'ps-ag-' + group.key">
                    <h3 :id="'ps-ag-' + group.key" class="ps-group-title">
                      <ic :name="group.icon"></ic>
                      <span>{{ group.title }}</span>
                      <span class="ps-group-count">{{ group.agents.length === 1 ? '1 agent' : group.agents.length + ' agents' }}</span>
                    </h3>
                    <p v-if="group.key === 'same' && groupMatchLine(group)" class="ps-same-line">{{ groupMatchLine(group) }}</p>
                    <template v-if="groupDetailAgents(group).length">${AGENT_PLAN}</template>
                  </section>
                </div>
              </template>
            </template>
          </template>
        </template>
      </div>
    </section>`,
  });
});
