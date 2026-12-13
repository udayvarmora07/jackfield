/* Skills table and keyboard navigation. Disk operations stay in the app. */
"use strict";

const WORKING_CELL = Object.freeze({ status: "working", label: "Working…", actionable: false });

const SORTS = Object.freeze([{ id: "name", label: "A to Z" }, { id: "size", label: "Largest first" }, { id: "places", label: "In most places" }]);

window.Jackfield.register((app) => {
  app.component("jf-skills-screen", {
    props: {
      rows: { type: Array, default: () => [] },
      agents: { type: Array, default: () => [] },
      panel: { default: null },
      panelListeners: { type: Object, default: () => ({}) },
      selected: { default: null },
      loading: Boolean,
      trackingNotices: { type: Array, default: () => [] },
      firstLaunch: Boolean,
      route: { default: null },
      busy: Boolean,
      error: { default: null },
      loaded: Boolean,
      agentsFound: Boolean,
      sharedReaders: { type: Array, default: null },
      projects: { type: Array, default: () => [] },
      showing: { default: null },
      changedRows: { type: Array, default: () => [] },
      working: { type: Array, default: () => [] },
      attentionCount: Number,
      attentionDetail: String,
      sheetViewport: Boolean,
      aiAvailable: Boolean,
      lookedIn: { type: Array, default: () => [] },
    },
    emits: ["select", "open-skill", "close-panel", "manage-agents", "first-launch-done",
      "refresh", "view-change", "tracking-action", "batch", "ask-ai"],
    data() {
      return { query: "", onlyAttention: false, limit: 50, place: "", sort: "name",
        focusRow: 0, focusCol: 0, menu: null, panelFocus: false, narrow: false,
        phonePlace: "", phoneTools: false, sheetOpener: null, restorePending: false, checked: [], batchPlace: "", campHover: "", campFocus: "" };
    },
    computed: {
      /* The places a first scan reads, by name. The folder paths are not listed: the server resolves them
       * (a configured Claude directory, for one), and nothing here may claim progress the app cannot see. */
      scanPlaces() { return ["Claude Code", "Codex", "OpenCode", "Grok Build", "Gemini CLI", "Antigravity", "Command Code", "Shared folder"]; },
      sorts: () => SORTS,
      sortLabel() { return SORTS.find((option) => option.id === this.sort)?.label; },
      filtered() {
        const { wordsOf, matches } = window.Jackfield.palette, words = wordsOf(this.query);
        const result = this.rows.filter((row) => {
          if (this.onlyAttention && !row.attention) return false;
          return matches([row.name, row.description, row.category, row.presentIn].join(" "), words);
        });
        return result.sort((a, b) => this.compareRows(a, b));
      },
      sharedReaderText() {
        if (!Array.isArray(this.sharedReaders)) return "Reader information is unavailable. It has no switch of its own.";
        if (!this.sharedReaders.length) return "No tracked agent currently reads it. It has no switch of its own.";
        return "Shown while " + window.SkillsV2Model.join(this.sharedReaders) + (this.sharedReaders.length === 1 ? " reads" : " read") + " it. It has no switch of its own.";
      },
      /* Text that reads like a question rather than a name to filter by. */
      readsLikeQuestion() { const q = this.query.trim(); return /\?$/.test(q) || q.split(/\s+/).length >= 5; },
      batchLimit() { return window.SkillsV2Model.BATCH_LIMIT; },
      visibleRows() { return this.filtered.slice(0, this.limit); },
      closeName() {
        if (!this.query || this.filtered.length) return null;
        const candidates = this.onlyAttention ? this.rows.filter((row) => row.attention) : this.rows;
        return window.Jackfield.palette.closeName(this.query, candidates);
      },
      validPlace() { return this.agents.some((agent) => agent.id === this.place) ? this.place : ""; },
      currentAgent() {
        const place = this.validPlace || (this.narrow ? this.selected?.agent || this.phonePlace : null);
        return this.agents.find((agent) => agent.id === place) || this.agents[0];
      },
      columns() {
        if (!this.narrow && !this.validPlace) return this.agents;
        return this.currentAgent ? [this.currentAgent] : [];
      },
      batchAgent() {
        return this.agents.find((agent) => agent.id === this.batchPlace) || this.currentAgent;
      },
      sheet() { return this.sheetViewport && !!this.panel; },
      /* The Shared folder and the project are places, not agents. */
      agentTotal() { return this.agents.filter((agent) => agent.kind !== "shared" && agent.kind !== "project").length; },
      topNotices() { return this.trackingNotices.filter((notice) => notice.key !== "found"); },
      foundNotices() { return this.trackingNotices.filter((notice) => notice.key === "found"); },
      showingName() { return this.showing ? this.showing.split("/").filter(Boolean).at(-1) : "None"; },
    },
    watch: {
      query() { this.resetGrid(); this.viewChange(); },
      onlyAttention() { this.resetGrid(); this.viewChange(); },
      place() { this.resetGrid(); this.viewChange(); },
      sort() { this.resetGrid(); },
      route: { immediate: true, handler(route) {
        if (!route) return;
        this.query = route.search || "";
        this.onlyAttention = route.only === "problems";
        this.place = route.agent || "";
        if (this.selected && this.filtered.findIndex((row) => row.name === this.selected.name) >= this.limit) this.extendToSelection();
      } },
      trackingNotices() { this.focusHeadingAfterRemoval(".jf-skills-notices"); },
      firstLaunch(showing) {
        if (!showing) this.focusHeadingAfterRemoval(".jf-skills-welcome");
      },
      columns() { this.focusCol = Math.min(this.focusCol, this.columns.length); },
      visibleRows() { this.focusRow = Math.min(this.focusRow, Math.max(0, this.visibleRows.length - 1)); },
      panel(next, previous) {
        if (!next && previous?.state === "stop-tracking") this.focusCell();
      },
      filtered(rows) {
        const shown = new Set(rows.map((row) => row.name));
        this.checked = this.checked.filter((name) => shown.has(name));
        if (this.selected && !shown.has(this.selected.name)) this.$emit("close-panel");
      },
      selected(next, previous) {
        this.campHover = ""; this.campFocus = "";
        if (next) { this.phonePlace = next.agent; this.keepSelectedInView(); }
        if (!next && previous && this.route?.selected) this.$emit("close-panel");
        if (!next && previous && this.sheetViewport && this.panel?.state !== "stop-tracking") {
          const index = this.visibleRows.findIndex((row) => row.name === previous.name);
          if (index >= 0) {
            this.focusRow = index;
            this.focusCol = this.columns.findIndex((column) => column.id === previous.agent) + 1;
          }
          this.restoreSheetFocus();
        }
      },
    },
    mounted() {
      this.media = window.matchMedia("(max-width: 600px)");
      this.setViewport(this.media);
      this.media.addEventListener("change", this.setViewport);
      this.extendToSelection();
      this.keepSelectedInView();
      document.addEventListener("pointerdown", this.dismissOutside);
      document.addEventListener("focusin", this.dismissOutside);
    },
    beforeUnmount() {
      this.media.removeEventListener("change", this.setViewport);
      document.removeEventListener("pointerdown", this.dismissOutside);
      document.removeEventListener("focusin", this.dismissOutside);
    },
    methods: {
      plural(n, one, many) { return window.SkillsV2Model.plural(n, one, many); },
      markOf(notice) { return window.SkillsV2Model.agentMark(notice.id, notice.name); },
      setViewport(media) { this.narrow = media.matches; },
      compareRows(a, b) {
        const alphabetical = a.name.localeCompare(b.name);
        if (this.sort === "size") return b.tokens - a.tokens || alphabetical;
        if (this.sort === "places") return b.places - a.places || alphabetical;
        return alphabetical;
      },
      viewChange() {
        const sel = this.route?.selected;
        this.$emit("view-change", { q: this.query, agent: this.place, only: this.onlyAttention ? "problems" : "", sel });
      },
      resetGrid() { this.limit = 50; this.focusRow = 0; this.focusCol = 0; this.extendToSelection(); },
      extendToSelection() {
        if (!this.selected) return;
        const index = this.filtered.findIndex((row) => row.name === this.selected.name);
        if (index >= this.limit) this.limit = Math.ceil((index + 1) / 50) * 50;
      },
      clearFilters() {
        this.onlyAttention = false;
        this.useFilter("");
      },
      useFilter(text) {
        this.query = text;
        if (this.narrow) this.phoneTools = true;
        this.$nextTick(() => this.$refs.filter?.focus());
      },
      cell(row, agent) {
        return this.working.includes(row.name + ":" + agent.id) ? WORKING_CELL :
          row.cells[agent.id] || { status: "unknown", label: "Unknown" };
      },
      /* The side panel narrows the table, which can push the square the user just chose out of view. */
      keepSelectedInView() {
        this.$nextTick(() => {
          if (this.sheetViewport) return;
          this.$el.querySelector?.(".jf-square.is-selected")?.scrollIntoView({ block: "nearest", inline: "nearest" });
        });
      },
      selectedCell(row, agent) { return this.selected?.name === row.name && this.selected?.agent === agent.id; },
      choose(row, agent, opener, focusPanel = false, primary = false) {
        if (!this.sheet) this.sheetOpener = opener;
        this.panelFocus = false;
        if (focusPanel || this.sheetViewport) this.$nextTick(() => { this.panelFocus = true; });
        this.$emit("select", { name: row.name, agent: agent.id, focusPanel, primary });
      },
      chooseRow(row, event) {
        if (!this.narrow || !this.currentAgent || event.target.closest("button, label, input, a")) return;
        const opener = event.currentTarget.querySelector('[data-grid-col="0"]');
        this.choose(row, this.currentAgent, opener);
      },
      restoreSheetFocus() {
        if (this.restorePending) return;
        this.restorePending = true;
        // The opener matters only for the phone sheet. On desktop the grid cell the keyboard last
        // reached keeps focus, as it did before sheets existed.
        const opener = this.sheetViewport ? this.sheetOpener : null;
        this.sheetOpener = null;
        this.$nextTick(() => {
          try {
            const target = [opener, this.gridControl(), this.$refs.filter, this.$refs.phonePlace, this.$refs.heading]
              .find((control) => control?.isConnected && !control.matches(":disabled") &&
                !control.closest("[inert]") && control.getClientRects().length);
            target?.focus();
          } finally { this.restorePending = false; }
        });
      },
      gridControl() {
        return this.$el.querySelector('[data-grid-row="' + this.focusRow + '"][data-grid-col="' + this.focusCol + '"]');
      },
      focusCell() {
        this.$nextTick(() => (this.gridControl() || this.$refs.filter)?.focus());
      },
      focusHeadingAfterRemoval(container) {
        const button = document.activeElement;
        if (!button?.matches("button:focus-visible") || !button.closest(container) || !this.$el.contains(button)) return;
        this.$nextTick(() => {
          const heading = this.$refs.heading;
          if (!button.isConnected && document.hasFocus() && document.activeElement === document.body &&
              heading?.isConnected && !heading.closest("[inert]")) heading.focus();
        });
      },
      keyGrid(event, row, agent, ri, ci) {
        if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey) {
          event.preventDefault();
          if (this.narrow) this.phoneTools = true;
          this.$nextTick(() => this.$refs.filter?.focus());
          return;
        }
        const movement = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[event.key];
        if (movement || event.key === "Home" || event.key === "End") {
          event.preventDefault();
          if ((event.ctrlKey || event.metaKey) && ["Home", "End"].includes(event.key)) {
            this.focusRow = event.key === "Home" ? 0 : this.visibleRows.length - 1;
            this.focusCol = event.key === "Home" ? 0 : this.columns.length;
            this.focusCell();
            return;
          }
          this.moveGrid(event.key, movement, ri, ci);
          return;
        }
        if (!row) return;
        if (event.key === "Enter" && agent) {
          event.preventDefault(); this.choose(row, agent, event.currentTarget, true);
        } else if (event.key === " " && event.shiftKey) {
          event.preventDefault();
          if (!event.repeat) this.toggleRow(row.name);
        } else if (event.key === " " && agent && !event.ctrlKey && !event.metaKey && !event.altKey) {
          event.preventDefault();
          if (!event.repeat) this.choose(row, agent, event.currentTarget, false, this.cell(row, agent).actionable);
        }
      },
      moveGrid(key, movement, row, column) {
        const minRow = column > 0 && !this.narrow ? -1 : 0;
        this.focusRow = Math.max(minRow, Math.min(this.visibleRows.length - 1, row + (movement?.[0] || 0)));
        const minColumn = this.focusRow < 0 ? 1 : 0;
        const nextColumn = key === "Home" ? minColumn : key === "End" ? this.columns.length : column + (movement?.[1] || 0);
        this.focusCol = Math.max(minColumn, Math.min(this.columns.length, nextColumn));
        this.focusCell();
      },
      toggleRow(name) {
        this.checked = this.checked.includes(name) ? this.checked.filter((row) => row !== name) : [...this.checked, name];
      },
      closePanel() { this.$emit("close-panel"); this.panelFocus = false; this.restoreSheetFocus(); },
      dismissOutside(event) {
        if (!(event.target instanceof Element)) return;
        if (event.target.closest(".jf-grid-menu")?.dataset.agent !== this.menu) this.menu = null;
        for (const picker of this.$el.querySelectorAll(".jf-project-picker, .jf-toolbar-picker")) {
          if (!picker.contains(event.target)) picker.open = false;
        }
      },
      chooseToolbar(ref, key, value) {
        this[key] = value;
        if (key === "place" && this.selected && value && this.selected.agent !== value) this.$emit("close-panel");
        const picker = this.$refs[ref];
        picker.open = false;
        picker.querySelector("summary").focus();
      },
      closeToolbar(event) {
        const picker = event.currentTarget;
        picker.open = false;
        picker.querySelector("summary").focus();
      },
      closeMenu(event) {
        this.menu = null;
        event.currentTarget.querySelector("button")?.focus();
      },
      trackingAction(action, id) {
        this.menu = null;
        if (action === "stop") {
          this.focusRow = this.narrow ? 0 : -1;
          this.focusCol = Math.max(0, this.columns.findIndex((column) => column.id === id) + 1);
          this.panelFocus = true;
        }
        this.$emit("tracking-action", { action, id });
      },
      closeProjectPicker(returnFocus = false) {
        const picker = this.$refs.projectPicker;
        if (!picker) return;
        picker.open = false;
        if (returnFocus) picker.querySelector("summary").focus();
      },
      showProject(path) {
        this.closeProjectPicker(true);
        this.$emit("tracking-action", { action: "show-project", path });
      },
      selectPlace(event) {
        this.place = event.target.value;
        if (this.selected && this.place && this.selected.agent !== this.place) this.$emit("close-panel");
      },
    },
    template: `<section class="jf-skills-screen" aria-labelledby="h1">
      <div :inert="sheet">
        <div class="jf-skills-title-row">
          <div><h1 id="h1" ref="heading" tabindex="-1">Skills</h1><span v-if="loaded" class="jf-skills-subtitle">{{ !agents.length && agentsFound ? 'No agents are tracked' : rows.length + (narrow ? '' : ' skills') + ' in ' + agents.length + ' places' }}</span></div>
          <a class="sm-btn sm-btn--page" href="#/new"><ic name="plus" cls="i-s"></ic>New skill</a>
        </div>
        <div class="jf-skills-notices">
          <div v-for="notice in topNotices" :key="notice.key" class="jf-skills-notice" :class="'jf-skills-notice--' + notice.key" role="region" :aria-label="notice.title">
            <ic :name="notice.key === 'disk' ? 'refresh' : 'warn'"></ic>
            <div class="jf-notice-body"><p><strong>{{ notice.title }}</strong> <span v-if="notice.text">{{ notice.text }}</span></p>
              <details v-if="notice.details"><summary>Details</summary>
                <dl><dt>File</dt><dd><code translate="no">{{ notice.details.file }}</code></dd><template v-if="notice.details.reason"><dt>Reason</dt><dd>{{ notice.details.reason }}</dd></template></dl>
                <p class="sm-hint">The file is kept as a copy beside it before the first new save.</p>
              </details>
            </div>
            <template v-for="action in notice.actions" :key="action.action">
              <button v-if="action.action === 'dismiss-broken'" type="button" class="sm-btn sm-btn--icon sm-btn--quiet" aria-label="Dismiss" @click="$emit('tracking-action', action)"><ic name="close"></ic></button>
              <button v-else type="button" class="sm-btn" :class="{ 'sm-btn--accent': notice.key === 'disk' }" @click="$emit('tracking-action', action)">{{ action.label }}</button>
            </template>
          </div>
        </div>
        <div v-if="error" class="jf-skills-notice" role="alert">{{ error }}
          <button type="button" class="sm-btn" :disabled="loading" @click="$emit('refresh')">Try again</button>
        </div>
        <jf-attention-banner v-if="loaded && !firstLaunch && agents.length" :count="attentionCount" :detail="attentionDetail" :pressed="onlyAttention" @toggle="onlyAttention = !onlyAttention"></jf-attention-banner>
        <div class="jf-skills-notices">
          <div v-for="notice in foundNotices" :key="notice.key" class="jf-skills-notice jf-skills-notice--found" role="region" :aria-label="notice.title">
            <span class="jf-agent-mark sm-ag" :data-a="markOf(notice).mark" aria-hidden="true">{{ markOf(notice).initials }}</span>
            <div class="jf-notice-body"><p><strong>{{ notice.title }}</strong> <span>{{ notice.text }}</span></p></div>
            <button v-for="(action, index) in notice.actions" :key="action.action" type="button" class="sm-btn" :class="{ 'sm-btn--quiet': index }"
              @click="$emit('tracking-action', action)">{{ action.label }}</button>
          </div>
        </div>
        <section v-if="!loaded && loading" class="jf-skills-card jf-skills-scanning" aria-busy="true">
          <div role="status" class="jf-scan-head"><span class="sm-ring" aria-hidden="true"></span><h2>Looking for your agents…</h2></div>
          <div class="jf-scan-body"><p>Checking the usual skill folder of each coding agent. This takes a few seconds.</p>
            <ul class="jf-scan-places" aria-label="Where Sneck is looking"><li v-for="name in scanPlaces" :key="name">{{ name }}</li></ul>
            <p class="jf-scan-note">Only reading. Nothing on disk changes.</p>
            <jf-placeholder></jf-placeholder>
          </div>
        </section>
        <section v-else-if="loaded && firstLaunch" class="jf-skills-empty jf-skills-welcome">
          <svg class="jf-face" viewBox="0 0 256 256" aria-hidden="true"><use href="#sneck-awake"></use></svg><p>Welcome to Sneck</p><h2>Found <template v-if="agentTotal">{{ plural(agentTotal, 'agent') }} and </template>{{ plural(rows.length, 'skill') }}</h2>
          <div v-for="agent in agents" :key="agent.id" class="jf-welcome-agent">
            <jf-agent :agent="{...agent, path: ''}"></jf-agent><span>{{ plural(agent.count, 'skill') }}</span>
            <span class="jf-welcome-path" :title="agent.path">{{ agent.path }}</span>
          </div>
          <div class="jf-welcome-tip"><span>Tip: click any square in the table to turn a skill on or off for that agent.</span>
            <button type="button" class="sm-btn sm-btn--accent" @click="$emit('first-launch-done')">Show my skills</button>
          </div>
        </section>
        <section v-else-if="loaded && !agents.length" class="jf-skills-card jf-skills-hero">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3a2 2 0 0 0-2 2"/><path d="M19 3a2 2 0 0 1 2 2"/><path d="M21 19a2 2 0 0 1-2 2"/><path d="M5 21a2 2 0 0 1-2-2"/><path d="M9 3h1"/><path d="M9 21h1"/><path d="M14 3h1"/><path d="M14 21h1"/><path d="M3 9v1"/><path d="M21 9v1"/><path d="M3 14v1"/><path d="M21 14v1"/></svg>
          <template v-if="agentsFound">
            <h2>No agents are tracked.</h2>
            <p>Pick the agents you use and their skills come back to this table. Every skill file is still on disk.</p>
            <button type="button" class="sm-btn sm-btn--accent sm-btn--page" @click="$emit('manage-agents')">Choose agents</button>
            <p class="sm-hint">This happens when the tracking settings were edited by hand, or when every tracked agent’s folder is gone.</p>
          </template>
          <template v-else>
            <h2>No agent skills found yet</h2>
            <p>Sneck looked in the usual places and found no skill folders. If your agent keeps skills somewhere else, add that folder.</p>
            <div v-if="lookedIn.length" class="jf-looked"><h3>Where we looked</h3><ul><li v-for="folder in lookedIn" :key="folder" translate="no">{{ folder }}</li></ul></div>
            <div class="jf-hero-actions"><a href="#/settings/tracking/add-agent" class="sm-btn sm-btn--accent sm-btn--page">Add a folder</a>
              <button type="button" class="sm-btn sm-btn--page" @click="$emit('refresh')">Look again</button></div>
          </template>
        </section>
        <template v-else-if="loaded">
          <div v-if="narrow" class="jf-skills-toolbar jf-skills-phone-tools">
            <label class="jf-skills-phone-agent">Showing
              <select ref="phonePlace" class="sm-btn" aria-label="Showing place" :value="currentAgent?.id" @change="selectPlace">
                <option v-for="agent in agents" :key="agent.id" :value="agent.id">{{ agent.name }}</option>
              </select>
            </label>
            <a href="#/settings/tracking">Manage agents</a>
            <button type="button" class="sm-btn" :aria-expanded="phoneTools" aria-controls="jf-hero-table-tools" @click="phoneTools = !phoneTools">{{ query || onlyAttention ? 'Filters on' : 'Filter and sort' }}</button>
          </div>
          <div v-show="!narrow || phoneTools" id="jf-hero-table-tools" class="jf-skills-toolbar">
            <label class="jf-skills-filter"><span class="sr-only">Filter skills</span>
              <input ref="filter" v-model="query" placeholder="Filter by name or what it does" type="search"><kbd aria-hidden="true">/</kbd>
            </label>
            <details ref="placePicker" class="jf-toolbar-picker jf-skills-desktop-agent" @keydown.esc.stop="closeToolbar($event)">
              <summary class="sm-btn" :aria-label="'Place: ' + (validPlace ? currentAgent.name : 'All places')">{{ validPlace ? currentAgent.name : 'All places' }}<svg class="jf-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></summary>
              <div class="jf-toolbar-choices" role="group" aria-label="Place">
                <button type="button" :aria-pressed="!validPlace" @click="chooseToolbar('placePicker', 'place', '')">All places</button>
                <button v-for="agent in agents" :key="agent.id" type="button" :aria-pressed="validPlace === agent.id" @click="chooseToolbar('placePicker', 'place', agent.id)">{{ agent.name }}</button>
              </div>
            </details>
            <details ref="sortPicker" class="jf-toolbar-picker jf-sort-picker" @keydown.esc.stop="closeToolbar($event)">
              <summary class="sm-btn" :aria-label="'Sort: ' + sortLabel">{{ sortLabel }}<svg class="jf-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></summary>
              <div class="jf-toolbar-choices" role="group" aria-label="Sort">
                <button v-for="option in sorts" :key="option.id" type="button" :aria-pressed="sort === option.id" @click="chooseToolbar('sortPicker', 'sort', option.id)">{{ option.label }}</button>
              </div>
            </details>
            <details v-if="projects.length" ref="projectPicker" class="jf-project-picker"
              @keydown.esc.stop="closeProjectPicker(true)">
              <summary class="sm-btn"><span class="jf-agent-mark sm-ag" data-a="PJ" aria-hidden="true"></span>Project: {{ showingName }}<svg class="jf-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></summary>
              <div class="jf-project-choices">
                <p aria-hidden="true">Show in the table</p>
                <button type="button" :disabled="busy" :aria-pressed="!showing" @click="showProject('')"><ic name="check"></ic><span>None</span></button>
                <button v-for="project in projects" :key="project.path" type="button"
                  :disabled="busy || project.status !== 'ok'" :aria-pressed="showing === project.path"
                  @click="showProject(project.path)"><ic name="check"></ic><span>{{ project.path.split('/').filter(Boolean).at(-1) }}<small translate="no">{{ project.path }}{{ project.status === 'ok' ? '' : ' (folder unavailable)' }}</small></span></button>
                <a href="#/settings/tracking/add-project">Add project folder</a>
                <a href="#/settings/tracking">Manage project folders</a>
              </div>
            </details>
            <span class="jf-grid-count" aria-live="polite">Showing {{ visibleRows.length }} of {{ rows.length }}</span>
            <button type="button" class="sm-btn" :disabled="loading" @click="$emit('refresh')">{{ loading ? 'Refreshing…' : 'Refresh files' }}</button>
            <button v-if="narrow && attentionCount" type="button" class="sm-btn" :aria-pressed="onlyAttention" @click="onlyAttention = !onlyAttention">Show only these</button>
          </div>
          <div v-if="checked.length" class="jf-skills-toolbar">
            <span>{{ checked.length }} selected</span>
            <label><span class="sr-only">Destination</span><select class="sm-btn" v-model="batchPlace">
              <option value="">Current place</option>
              <option v-for="agent in agents" :key="agent.id" :value="agent.id">{{ agent.name }}</option>
            </select></label>
            <button type="button" class="sm-btn" :disabled="busy || !batchAgent || checked.length > batchLimit"
              @click="$emit('batch', {names: checked.slice(), agent: batchAgent.id})">Make these match in {{ batchAgent?.name }}</button>
            <button type="button" class="sm-btn sm-btn--quiet" @click="checked = []">Clear selection</button>
            <p v-if="checked.length > batchLimit" role="status">Select {{ batchLimit }} skills or fewer for one change.</p>
          </div>
        </template>
      </div>
      <div class="jf-skills-content" :class="{ 'has-panel': !!panel }" v-if="loaded && !firstLaunch && agents.length">
        <div class="jf-skills-main" :inert="sheet">
        <div class="jf-skills-table-wrap">
          <p v-if="aiAvailable && filtered.length && readsLikeQuestion" class="jf-skills-ask">That reads like a question. <button type="button" class="sm-btn" @click="$emit('ask-ai', query.trim())">Ask AI which skill fits</button></p>
          <div v-if="!rows.length" class="jf-skills-empty jf-skills-hero"><h2>No skills yet</h2><p>Create a skill or add one from a folder.</p><a class="sm-btn sm-btn--page" href="#/advanced/install">Add from source</a></div>
          <div v-else-if="!filtered.length" class="jf-skills-empty jf-no-match">
            <p><strong>No skills match this filter.</strong> Try fewer words, or clear the filter.</p>
            <div class="jf-no-match-actions"><button type="button" class="sm-btn" @click="clearFilters">Clear filters</button>
              <p v-if="closeName">Did you mean <button type="button" class="sm-btn" @click="useFilter(closeName.name)">{{ closeName.name }}</button>?</p></div>
            <div v-if="aiAvailable && query.trim()" class="jf-no-match-ai"><button type="button" class="sm-btn" @click="$emit('ask-ai', query.trim())">Ask AI which skill fits</button>
              <span class="sm-hint">Sends your words and each skill’s name and short description. Never a skill’s text.</span></div>
          </div>
          <table v-else class="jf-grid" role="grid" aria-label="Skills table" :style="{ '--jf-grid-places': columns.length }"
            :aria-rowcount="filtered.length + (narrow ? 0 : 1)" :aria-colcount="columns.length + 1">
            <colgroup><col class="jf-grid-skill-column"><col v-for="agent in columns" :key="agent.id"></colgroup>
            <thead><tr><th scope="col">Skill</th>
              <th v-for="(agent, ai) in columns" :key="agent.id" scope="col" class="jf-grid-agent jf-grid-phone-current">
                <jf-agent :agent="agent" :title="agent.path"></jf-agent>
                <div class="jf-grid-menu" :data-agent="agent.id" @keydown.esc.stop="closeMenu($event)">
                  <button type="button" :aria-label="agent.name + ' options'" :aria-expanded="menu === agent.id"
                    :tabindex="focusRow === -1 && focusCol === ai + 1 ? 0 : -1" data-grid-row="-1" :data-grid-col="ai + 1"
                    @focus="focusRow = -1; focusCol = ai + 1" @keydown="keyGrid($event, null, agent, -1, ai + 1)"
                    @click="menu = menu === agent.id ? null : agent.id"><svg class="jf-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
                  <div v-if="menu === agent.id">
                    <p class="jf-menu-head"><strong>{{ agent.name }}</strong><small v-if="agent.formerly">formerly {{ agent.formerly }}</small><small>{{ plural(agent.count, 'skill') }}</small></p>
                    <p v-if="agent.kind === 'shared'">{{ sharedReaderText }}</p>
                    <template v-else-if="agent.kind !== 'project'">
                      <button type="button" :disabled="busy || !agent.canStop" @click="trackingAction('stop', agent.id)">Stop tracking {{ agent.name }}…</button>
                      <span v-if="!agent.canStop">At least one agent stays tracked.</span>
                      <button type="button" @click="trackingAction('details', agent.id)">{{ agent.name }} details</button>
                    </template>
                    <button type="button" @click="menu = null; $emit('manage-agents')">Manage agents</button>
                  </div>
                </div>
              </th>
            </tr></thead>
            <tbody><tr v-for="(row, ri) in visibleRows" :key="row.name" :aria-rowindex="ri + (narrow ? 1 : 2)"
              :aria-selected="checked.includes(row.name)" :class="{ 'is-changed': changedRows.includes(row.name) }"
              @click="chooseRow(row, $event)">
              <th scope="row" class="jf-grid-skill">
                <label class="jf-grid-checkbox"><input type="checkbox" tabindex="-1" v-model="checked" :value="row.name" :aria-label="'Select ' + row.name"></label>
                <button type="button" :tabindex="focusRow === ri && focusCol === 0 ? 0 : -1" :data-grid-row="ri" data-grid-col="0"
                  :aria-keyshortcuts="'Shift+Space'" @focus="focusRow = ri; focusCol = 0" @keydown="keyGrid($event, row, null, ri, 0)"
                  @click="narrow && currentAgent ? choose(row, currentAgent, $event.currentTarget) : $emit('open-skill', row.name)">{{ row.name }}</button>
                <span v-if="changedRows.includes(row.name)" class="sm-tag jf-grid-tag">Changed</span>
                <span class="jf-grid-description">{{ row.description }}</span><span class="jf-grid-verdict" :class="{ 'has-attention': row.attention }">{{ row.verdict }}</span>
              </th>
              <td v-for="(agent, ai) in columns" :key="agent.id" class="jf-grid-phone-current">
                <jf-square :status="cell(row, agent).status" :label="cell(row, agent).label"
                  :class="{ 'is-camp': selected?.name === row.name && cell(row, agent).status === 'version-' + (campFocus || campHover) }"
                  :accessible-label="row.name + ' in ' + agent.name + ': ' + cell(row, agent).label" :selected="selectedCell(row, agent)"
                  :tabindex="focusRow === ri && focusCol === ai + 1 ? 0 : -1" :data-grid-row="ri" :data-grid-col="ai + 1"
                  :data-grid-key="row.name + ':' + agent.id"
                  @focus="focusRow = ri; focusCol = ai + 1" @keydown="keyGrid($event, row, agent, ri, ai + 1)"
                  @select="choose(row, agent, $event.currentTarget)"></jf-square>
              </td>
            </tr></tbody>
          </table>
          <button v-if="visibleRows.length < filtered.length" type="button" class="jf-skills-more sm-btn" @click="limit += 50">Show 50 more</button>
        </div>
          <p v-if="filtered.length" class="jf-skills-hint">
            <span><kbd class="sm-kbd">↑</kbd> <kbd class="sm-kbd">↓</kbd> <kbd class="sm-kbd">←</kbd> <kbd class="sm-kbd">→</kbd> move between squares</span>
            <span><kbd class="sm-kbd">Space</kbd> turn on or off</span><span><kbd class="sm-kbd">Enter</kbd> open</span>
            <span><kbd class="sm-kbd">Shift</kbd> <kbd class="sm-kbd">Space</kbd> select row</span><span><kbd class="sm-kbd">/</kbd> search</span>
          </p>
          <footer class="jf-skills-footer"><a v-if="!narrow" href="#/settings/tracking">Manage agents</a></footer>
        </div>
        <div v-if="sheet" class="jf-panel-scrim" aria-hidden="true" @click.self="closePanel"></div>
        <jf-side-panel v-if="panel" :panel="panel" :modal="sheet" :focus-heading="panelFocus" @close="closePanel"
          @open-skill="$emit('open-skill', panel.skill)" @camp-hover="campHover = $event" @camp-focus="campFocus = $event"
          v-on="panelListeners"></jf-side-panel>
      </div>
    </section>`,
  });
});
