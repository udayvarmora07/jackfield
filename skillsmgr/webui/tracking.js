/* What to track: agents, project folders and tool groups. */
"use strict";

(function () {
const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const { api, post } = Domain;
const { markRaw } = Vue;
const Router = Jack.router;
const { plural } = Model;

/* ---------- What to track (agent tracking) ----------
 * The server filters every route by tracking.json; this mixin only reads the
 * report, writes the whole document back (PUT /api/tracking, revision-checked)
 * and offers Undo by putting the previous document back. Nothing on disk
 * outside tracking.json ever changes from here. */
const TRACK_GROUPS = Model.toolGroups.map((group) => ({ id: group.trackingId, key: group.key,
  name: group.trackingName, text: group.trackingText }));
const TRACK_RESERVED = ["shared folder", "global", "your library"];
const PREVIEW_ROWS = 6;
const trackClone = (value) => JSON.parse(JSON.stringify(value));
function trackingReport(report) {
  if (!Number.isInteger(report?.revision) || !report.settings?.agents || !report.settings.projects ||
      !report.settings.tool_groups || !Array.isArray(report.settings.custom_agents) || !report.file || !report.summary || !report.shared ||
      !report.tool_groups || ![report.agents, report.tracked, report.projects, report.newly_found].every(Array.isArray)) {
    throw new Error("The tracking settings could not be read.");
  }
  return markRaw(report);
}
const trackSlug = (name) => String(name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "agent";

/* "Claude Code's folder", but the Shared folder already says what it is. */
const folderOwner = (name) => /folder$/i.test(name) ? name : name + "’s folder";

Jack.register((app) => {
  app.component("jf-skills-preview", {
    props: { columns: Array, rows: Array, total: Number, highlight: String },
    methods: { plural },
    template: `<div class="trk-preview">
      <p class="trk-cap">The Skills table, as it will look</p>
      <h2>{{ plural(total, 'skill') }} in {{ plural(columns.length, 'column') }}</h2>
      <template v-if="columns.length && rows.length">
        <p class="trk-help">A few rows, so you can see each column.</p>
        <div class="trk-mini-wrap">
          <table class="trk-mini-t" aria-label="Preview of the Skills table">
            <thead><tr><th scope="col">Skill</th><th v-for="column in columns" :key="column.id" scope="col" :title="column.name" :class="{ hl: column.id === highlight }"><logo :agent="column" size="xs"></logo><span class="sr-only">{{ column.name }}</span></th></tr></thead>
            <tbody><tr v-for="row in rows" :key="row.name"><th scope="row" translate="no">{{ row.name }}</th>
              <td v-for="(column, i) in columns" :key="column.id" :class="{ hl: column.id === highlight }"><span :class="row.has[i] ? 'trk-dot' : 'trk-dash'" aria-hidden="true"></span><span class="sr-only">{{ row.has[i] ? 'Has it' : 'Not here' }}</span></td></tr></tbody>
          </table>
        </div>
      </template>
    </div>`,
  });
  app.component("jf-agent-peek", {
    props: { agent: Object, busy: Boolean, last: Boolean, status: String },
    emits: ["count", "remove", "close"],
    computed: {
      also() { return this.agent.folders_read.filter((read) => !read.own); },
      mark() { return Model.agentMark(this.agent.id, this.agent.name); },
    },
    methods: { folderOwner },
    template: `<div class="trk-details" :id="'trk-d-' + agent.id" @keydown.esc.stop="$emit('close')">
      <div class="trk-peek-head"><logo :agent="mark" size="xs"></logo><h3 tabindex="-1">{{ agent.name }}</h3>
        <button type="button" class="sm-btn sm-btn--quiet" @click="$emit('close')" :aria-label="'Close details for ' + agent.name">Close</button></div>
      <dl>
        <template v-if="agent.formerly"><dt>Formerly</dt><dd>{{ agent.formerly }}</dd></template>
        <dt>Folder</dt><dd><code translate="no">{{ agent.folder }}</code></dd>
        <template v-if="agent.project_folder"><dt>In projects</dt><dd><code translate="no">{{ agent.project_folder }}</code></dd></template>
        <dt>Skills</dt><dd>{{ status }}</dd>
        <template v-if="also.length"><dt>Also reads</dt><dd><ul class="trk-plain"><li v-for="read in also" :key="read.id + read.path">{{ folderOwner(read.name) }}<template v-if="!read.tracked"> · <span class="pill off">Not tracked</span></template> <code translate="no">{{ read.path }}</code></li></ul></dd></template>
      </dl>
      <label v-if="agent.has_project_folder" class="hl-row"><input type="checkbox" class="sm-check" role="switch" :checked="agent.count_projects" :aria-disabled="busy ? 'true' : null" @change="$event.target.checked = agent.count_projects; if (!busy) $emit('count', !agent.count_projects)"> Count project folders for {{ agent.name }}</label>
      <p v-if="agent.kind === 'custom'" class="trk-acts"><a class="sm-btn" :href="'#/settings/tracking/agent/' + agent.id">Edit</a><button type="button" class="sm-btn sm-btn--quiet" :disabled="busy || last" @click="$emit('remove')">Remove</button></p>
    </div>`,
  });
});
Jack.feature({
  data() {
    return { tracking: null, trackingError: "", trackingNotes: {}, trackingWarning: "", trackingReloadNeeded: false, trackOpen: "", trackHover: "", trackBrokenSeen: false,
      trackForm: null, trackCheckSeq: 0, trackSeq: 0 };
  },
  computed: {
    trackGroups() { return TRACK_GROUPS; },
    trackAgents() { return this.tracking ? this.tracking.agents : []; },
    trackTrackedCount() { return this.trackAgents.filter((a) => a.tracked).length; },
    trackSettingsLine() {
      const t = this.tracking; if (!t) return "";
      const s = t.summary;
      return `${plural(s.agents_tracked, "agent")}, ${plural(s.project_folders, "project folder")}, ${s.tool_groups_on === TRACK_GROUPS.length ? `${TRACK_GROUPS.length} tool groups` : `${s.tool_groups_on} of ${TRACK_GROUPS.length} tool groups`}`;
    },
    toolGroupsOn() {
      const on = this.tracking ? this.tracking.tool_groups : {};
      return Object.fromEntries(TRACK_GROUPS.map((g) => [g.key, on[g.id] !== false]));
    },
    /* AI actions beside a skill appear only while "AI assist" is tracked. */
    aiOn() { return !!(this.tracking && !this.trackingError && this.toolGroupsOn.ai); },
    aiOnSkillPage() { return !!(this.refCopy && this.aiOn); },
    /* A few real rows of the Skills table: one for each column where there is
     * one to show, then the most widely held skills. */
    trackPreviewRows() {
      const columns = this.tableColumns;
      const rows = this.tableRows.map((row) => ({ name: row.name,
        has: columns.map((column) => row.cells[column.id].status !== "missing") }));
      const spread = (row) => row.has.filter(Boolean).length;
      const picked = new Set();
      columns.forEach((_, i) => {
        if (picked.size >= PREVIEW_ROWS || [...picked].some((row) => row.has[i])) return;
        const found = rows.find((row) => row.has[i] && spread(row) === 1) || rows.find((row) => row.has[i]);
        if (found) picked.add(found);
      });
      for (const row of [...rows].sort((a, b) => spread(b) - spread(a))) {
        if (picked.size >= PREVIEW_ROWS) break;
        picked.add(row);
      }
      return [...picked].sort((a, b) => spread(b) - spread(a) || a.name.localeCompare(b.name));
    },
    trackPageTitle() {
      if (this.route.name === "add-project") return "Add project folder";
      const form = this.trackFormAgent;
      return form?.id ? "Edit " + form.baseName : "Add other agent";
    },
    trackSharedLine() {
      const shared = this.tracking.shared;
      if (!shared.shown) return "Hidden: no tracked agent reads it.";
      const names = shared.read_by.map((id) => this.trackAgent(id)?.name || id);
      return `Shown because ${Model.join(names)} ${names.length === 1 ? "reads" : "read"} it.`;
    },
    trackProjectName() {
      return String(this.trackForm?.check?.display || "").split("/").filter(Boolean).pop() || "this project";
    },
    trackProjectFound() {
      const preview = this.trackFormProject.check.preview;
      return preview.skill_folders.length
        ? `Found ${plural(preview.skill_count, "skill")} in ${plural(preview.skill_folders.length, "skill folder")}`
        : "Found the folder. It has no skill folders yet.";
    },
    trackNewlyFound() { return this.tracking && this.tracking.newly_found.length ? this.tracking.newly_found[0] : null; },
    trackShowing() {
      const t = this.tracking; if (!t || !t.showing) return null;
      return t.projects.find((p) => p.path === t.showing) || { path: t.showing, status: "missing" };
    },
    trackNotices() {
      const result = [];
      if (this.tracking?.file.state === "broken" && !this.trackBrokenSeen) result.push({
        key: "broken", title: "Your tracking settings couldn’t be read, so everything found is shown.",
        details: { file: this.tracking.file.path, reason: this.tracking.file.reason },
        actions: [{ label: "Open What to track", action: "manage" }, { label: "Dismiss", action: "dismiss-broken" }],
      });
      if (this.trackShowing && this.trackShowing.status !== "ok") result.push({
        key: "project", title: this.trackShowing.path + " can’t be found",
        actions: [{ label: "Choose another", action: "manage" }, { label: "Remove", action: "remove-project", path: this.trackShowing.path }],
      });
      if (this.trackNewlyFound) result.push({
        key: "found", id: this.trackNewlyFound.id, name: this.trackNewlyFound.name,
        title: "Found " + this.trackNewlyFound.name + (this.trackNewlyFound.skill_count != null
          ? " (" + plural(this.trackNewlyFound.skill_count, "skill") + ")" : "") + ".", text: "Track it?",
        actions: [{ label: "Track", action: "track-found" }, { label: "Not now", action: "found-later" }],
      });
      return result;
    },
    trackFormAgent() { const f = this.trackForm; return f && f.kind === "agent" ? f : null; },
    trackFormProject() { const f = this.trackForm; return f && f.kind === "project" ? f : null; },
    trackNameError() {
      const f = this.trackFormAgent; if (!f || f.saving) return "";
      const name = f.name.trim().replace(/\s+/g, " ");
      if (!name) return f.nameTouched ? "Give the agent a name." : "";
      if (name.length > 40) return "Use 40 characters or fewer.";
      if (/[\u0000-\u001f\u007f]/.test(name)) return "Use letters, numbers and spaces.";
      const lower = name.toLowerCase();
      if (TRACK_RESERVED.includes(lower)) return `“${name}” is already used in the app. Choose another name.`;
      const taken = this.trackAgents.find((a) => a.id !== f.id && a.name.replace(/\s+/g, " ").toLowerCase() === lower);
      return taken ? `${taken.name} is already an agent. Choose another name.` : "";
    },
    trackFolderInsideError() {
      const f = this.trackFormAgent; if (!f || !f.projectFolder.trim()) return "";
      const v = f.projectFolder.trim();
      if (v.startsWith("/") || v.startsWith("~")) return "Use a folder inside the project, such as .kilo/skills.";
      if (v.split(/[\\/]/).includes("..")) return "Stay inside the project folder.";
      return "";
    },
    trackFormDirty() {
      const f = this.trackForm; if (!f) return false;
      if (f.kind === "project") return !!f.path.trim();
      return f.path.trim() !== f.basePath || f.name.trim() !== f.baseName || f.projectFolder.trim() !== f.baseProject;
    },
    trackFormChange() {
      const f = this.trackFormAgent;
      if (!f?.id) return "";
      const agent = this.trackAgent(f.id);
      if (!agent) return "This agent was removed. Cancel to return to What to track.";
      if (agent.name === f.baseName && agent.folder === f.basePath && (agent.project_folder || "") === f.baseProject) return "";
      return "This agent’s saved settings changed. Cancel and reopen it to see the saved settings.";
    },
    trackFolderState() {
      const f = this.trackForm;
      if (!f?.path.trim()) return "empty";
      if (f.checking || f.check?.path !== f.path) return "checking";
      if (f.check.problems?.[0]?.code === "failed") return "unavailable";
      return f.check.ok ? "valid" : "invalid";
    },
    trackFormBlock() {
      const f = this.trackForm;
      if (!f || f.saving) return "";
      if (this.trackingReloadNeeded) return "Reload tracking settings before trying again.";
      if (this.trackFormChange) return this.trackFormChange;
      if (this.trackFolderState === "empty") return "Enter a folder to continue.";
      if (this.trackFolderState === "checking") return "Checking the folder…";
      if (this.trackFolderState === "invalid") return "Fix the folder to continue.";
      if (this.trackFolderState === "unavailable") return "Check the folder again to continue.";
      if (f.kind === "project") return "";
      if (!f.name.trim()) return "Give the agent a name to continue.";
      if (this.trackNameError) return "Fix the name to continue.";
      if (this.trackFolderInsideError) return "Fix the project folder, or leave it empty.";
      return "";
    },
    trackFormReady() {
      return !!this.trackForm && !this.trackForm.saving && !this.trackFormBlock;
    },
  },
  methods: {
    async loadTracking({ fresh = false } = {}) {
      /* A slower read must never replace a newer read or a save's answer. */
      const seq = ++this.trackSeq;
      try {
        const res = trackingReport(await api("/api/tracking", { fresh: fresh || this.trackingReloadNeeded }));
        if (seq !== this.trackSeq) return null;
        this.tracking = res;
        this.trackingError = "";
        if (this.trackingReloadNeeded) {
          this.trackingReloadNeeded = false;
          this.trackingWarning = "";
          if (this.trackForm && this.trackForm.error === this.trackingNotes._form) this.trackForm.error = "";
          this.trackingNotes = {};
        }
      } catch (e) { if (seq === this.trackSeq) this.trackingError = this.friendly(e.message); return null; }
      if (this.route.page === "tracking" && this.route.name && !this.trackForm) this.openTrackForm(this.route.name);
      return this.tracking;
    },

    async reloadTracking() {
      if (this.busy) return;
      const origin = document.activeElement, visit = this.screenVisit;
      this.busy = true;
      try {
        if (await this.loadTracking({ fresh: true })) await this.refresh({ fresh: true });
      } finally {
        this.busy = false;
        await this.$nextTick();
        if (visit === this.screenVisit && !origin?.isConnected) this.focusIfLost(document.getElementById("h1"));
      }
    },

    canSaveTracking() {
      if (!this.tracking || this.busy) return false;
      if (!this.trackingReloadNeeded) return true;
      if (this.route.page !== "tracking") this.toast("Reload tracking settings in What to track before changing them.", { err: true });
      return false;
    },

    trackAgent(id) { return this.trackAgents.find((a) => a.id === id) || null; },
    /* The document to send: the saved settings, with the effective tracked set
     * written out the first time the user chooses (the server marks every
     * agent found at that moment as seen). */
    trackDocument() {
      const t = this.tracking;
      const doc = trackClone(t.settings);
      doc.revision = t.revision;
      if (t.file.state !== "ok") { doc.custom_agents = []; }
      if (!doc.agents.chosen) { doc.agents.chosen = true; doc.agents.tracked = [...t.tracked]; }
      return doc;
    },
    async putTracking(doc) {
      const res = trackingReport(await api("/api/tracking", { method: "PUT", body: JSON.stringify(doc) }));
      this.trackSeq++;
      this.tracking = res;
      this.trackingError = "";
      return res;
    },
    clearTrackingUndo() {
      this.toasts.filter((note) => note.trackingUndoRevision !== null).forEach((note) => this.dismissToast(note));
    },
    async recoverTracking(error, { rowId = "", revision, visit, undo = false }) {
      this.trackingReloadNeeded = true;
      await this.loadTracking({ fresh: true });
      if (this.trackingReloadNeeded || this.tracking.revision !== revision) this.clearTrackingUndo();
      if (!this.trackingReloadNeeded && this.tracking.revision !== revision) await this.refresh({ fresh: true });
      const conflict = error.status === 409;
      const currentPage = this.route.page === "tracking" && visit === this.screenVisit;
      const conflictText = undo ? "Couldn’t undo: tracking settings changed in another window." : "These settings changed in another window.";
      const prefix = conflict ? conflictText
        : `Couldn’t confirm the tracking ${undo ? "Undo" : "change"}.`;
      const formChange = currentPage && rowId === "_form" ? this.trackFormChange : "";
      const state = this.trackingReloadNeeded ? "Reload tracking settings before trying again."
        : formChange || (currentPage ? "Current tracking settings are shown." : "Tracking settings were refreshed.");
      const reason = !conflict && error.status >= 400 && error.status < 500 ? " " + this.friendly(error.message) : "";
      const text = prefix + " " + state + reason;
      if (!currentPage) {
        this.toast(text, { err: true });
      } else if (rowId === "_form" || (!conflict && this.trackingRowPresent(rowId))) {
        this.trackingNotes = { ...this.trackingNotes, [rowId]: text };
      } else { this.trackingWarning = text; }
    },
    trackingRowPresent(id) {
      return !this.route.name && (this.trackAgents.some((agent) => agent.id === id) ||
        this.tracking.projects.some((project) => project.path === id) || TRACK_GROUPS.some((group) => group.id === id));
    },
    /* One change, saved at once, with Undo. `rowId` places a failure next to
     * the row that caused it instead of a toast far away. */
    async saveTracking(change, { message, undoText, rowId = "", undo = true } = {}) {
      if (!this.canSaveTracking()) return false;
      const visit = this.screenVisit;
      const before = trackClone(this.tracking.settings);
      const doc = this.trackDocument();
      change(doc);
      this.busy = true;
      this.trackingWarning = "";
      this.trackingNotes = { ...this.trackingNotes, [rowId || "_"]: "" };
      let saved, refreshed;
      try {
        try { saved = await this.putTracking(doc); }
        catch (error) { await this.recoverTracking(error, { rowId, revision: doc.revision, visit }); return false; }
        refreshed = await this.refresh({ fresh: true });
      } finally { this.busy = false; }
      /* Undo puts a whole earlier document back, so only the latest change may
       * offer it: an older Undo would also revert every change made since. */
      this.clearTrackingUndo();
      const text = [message, !refreshed && this.loadError ? "The Skills table could not be refreshed." : ""].filter(Boolean).join(" ");
      if (text) this.toast(text, undo ? { undoText: undoText || "Undone.", trackingUndoRevision: saved.revision,
        keepAt: rowId === "_form" ? "#/settings/tracking" : null, undo: async () => {
        await this.putTracking({ ...before, revision: saved.revision });
      } } : {});
      return true;
    },
    trackStatus(a) {
      if (a.folder_status === "missing") return a.kind === "custom" ? "Folder missing: not shown in the table" : "Not found on this computer";
      if (a.folder_status === "not-a-folder") return "That path isn't a folder: not shown in the table";
      if (a.folder_status === "unreadable") return "Its folder can't be read";
      if (a.folder_status === "outside-home") return "Its folder is outside your home folder: not shown";
      return a.tracked ? "Tracked" : "Not tracked";
    },
    /* The two number columns as words, for narrow screens and the details. */
    trackCounts(a) {
      const skills = a.skill_count == null ? "" : plural(a.skill_count, "skill");
      const only = a.tracked && a.only_here ? `${a.only_here.count} only here` : "";
      return [skills, only].filter(Boolean).join(" · ");
    },
    trackPeekStatus(a) { return a.folder_status === "ok" ? this.trackCounts(a) : this.trackStatus(a); },
    trackIsNew(a) { return !a.tracked && this.tracking.newly_found.some((found) => found.id === a.id); },
    trackProjectLine(p) {
      if (p.status !== "ok") return "Folder not found. It may have moved.";
      if (!p.skill_folders?.length) return "No skill folders yet";
      return `Found ${Model.join(p.skill_folders)} · ${plural(p.skill_count || 0, "skill")}`;
    },
    async trackPeekToggle(id) {
      this.trackOpen = this.trackOpen === id ? "" : id;
      if (!this.trackOpen) return;
      await this.$nextTick();
      document.getElementById("trk-d-" + id)?.querySelector("h3")?.focus();
    },
    trackPeekClose() {
      const id = this.trackOpen;
      this.trackOpen = "";
      this.$nextTick(() => document.getElementById("trk-f-" + id)?.focus());
    },
    trackLastAgent(a) { return a.tracked && this.trackTrackedCount <= 1; },
    trackToggle(a, on) {
      if (on) {
        return this.saveTracking((doc) => { doc.agents.tracked = [...new Set([...doc.agents.tracked, a.id])]; },
          { rowId: a.id, message: `Tracking ${a.name}.`, undoText: `Stopped tracking ${a.name} again.` });
      }
      this.askStopTracking(a.id);
    },
    /* What leaves the table, shared by the tracking dialog and Skills panel. */
    trackLeaving(id) {
      const a = this.trackAgent(id); if (!a) return null;
      const only = a.only_here;
      const lines = [`The ${a.name} column and its counts leave the table.`];
      let count = null;
      if (a.folder_status === "missing" || a.folder_status === "not-a-folder" || a.folder_status === "outside-home") lines.splice(0, 1, `${a.name} has nothing in the table now, so nothing leaves it.`);
      else if (a.folder_status !== "ok") lines.push(`${a.name}'s folder can't be read, so we can't count its skills.`);
      else if (!only) lines.push("Some skill folders couldn’t be fully read, so we can’t confirm how many skills will disappear.");
      else if (!only.count) { lines.push(`Every skill in ${a.name} also lives in another place that will stay visible.`); count = 0; }
      else { lines.push(`${plural(only.count, "skill lives", "skills live")} only in ${a.name} and will no longer show.`); count = only.count; }
      const custom = a.kind === "custom";
      /* The mini table preview (TablePreview): today's columns with their skill
       * counts, the leaving one marked. Shown only when a column really leaves. */
      const columns = this.agentInfos.map((inf) => ({ id: inf.id, name: inf.agent.name, count: inf.mine.length, leaving: inf.id === id }));
      return { agent: a, lines, count, columns: columns.some((c) => c.leaving) ? columns : [], names: only ? only.names : [], more: only ? Math.max(0, only.count - only.names.length) : 0,
        preview: count ? `Skills shown: ${this.fmt(this.shelfTotal)} → ${this.fmt(Math.max(0, this.shelfTotal - count))}` : "",
        safe: custom ? `Nothing on disk changes. ${a.folder} stays as it is.` : "Nothing on disk changes. You can track it again any time.",
        title: custom ? `Remove ${a.name}?` : `Stop tracking ${a.name}?`, confirm: custom ? `Remove ${a.name}` : `Stop tracking ${a.name}`, custom };
    },
    askStopTracking(id) {
      if (!this.canSaveTracking()) return;
      const leave = this.trackLeaving(id); if (!leave) return;
      if (this.trackLastAgent(leave.agent)) { this.trackingNotes = { ...this.trackingNotes, [id]: "At least one agent stays tracked." }; return; }
      this.openDialog({ title: leave.title, lines: leave.lines, columns: leave.columns, columnsAgent: leave.agent.name, cancel: leave.custom ? "Keep " + leave.agent.name : "Keep tracking", preview: leave.preview, names: leave.names, namesMore: leave.more,
        namesLabel: `See the ${plural(leave.count || 0, "skill")}`, safe: leave.safe, confirm: leave.confirm,
        onConfirm: () => this.stopTracking(id) });
    },
    stopTracking(id) {
      const a = this.trackAgent(id); if (!a) return;
      if (a.kind === "custom") {
        /* The server checks a re-added folder again, so a folder that is gone
         * could not come back: no Undo is offered then. */
        return this.saveTracking((doc) => {
          doc.custom_agents = doc.custom_agents.filter((c) => c.id !== id);
          doc.agents.tracked = doc.agents.tracked.filter((x) => x !== id);
        }, { rowId: id, message: `Removed ${a.name}. Its folder is unchanged.`, undoText: `${a.name} is back.`, undo: a.folder_status === "ok" });
      }
      return this.saveTracking((doc) => { doc.agents.tracked = doc.agents.tracked.filter((x) => x !== id); },
        { rowId: id, message: `Stopped tracking ${a.name}. Nothing on disk changed.`, undoText: `Tracking ${a.name} again.` });
    },
    trackCountProjects(a, on) {
      return this.saveTracking((doc) => { doc.agents.count_projects = { ...doc.agents.count_projects, [a.id]: on }; },
        { rowId: a.id, message: on ? `Counting project folders for ${a.name}.` : `Not counting project folders for ${a.name}.` });
    },
    trackGroup(group, on) {
      return this.saveTracking((doc) => { doc.tool_groups = { ...doc.tool_groups, [group.id]: on }; },
        { rowId: group.id, message: on ? `${group.name} is on. Its settings were kept.` : `${group.name} is off. Its settings are kept.` });
    },
    trackGroupByKey(key, on) { const g = TRACK_GROUPS.find((x) => x.key === key); if (g) this.trackGroup(g, on); },
    trackShowChoice(event, folder) {
      // Radio activation changes the entire group before change fires. Restore
      // the confirmed choice without moving focus while the save is pending.
      const confirmed = this.tracking?.showing || "";
      for (const radio of event.target.closest("fieldset").querySelectorAll('input[name="trk-show"]')) {
        radio.checked = radio.value === confirmed;
      }
      if (!this.busy) this.trackShow(folder);
    },
    trackShow(folder) {
      return this.saveTracking((doc) => { doc.projects.showing = folder; },
        { message: folder ? `Showing ${folder} in the table.` : "No project folder is shown in the table." });
    },
    trackRemoveProject(folder) {
      const row = this.tracking && this.tracking.projects.find((p) => p.path === folder);
      return this.saveTracking((doc) => {
        doc.projects.folders = doc.projects.folders.filter((f) => f !== folder);
        if (doc.projects.showing === folder) doc.projects.showing = null;
      }, { rowId: folder, message: `Removed ${folder} from the list. Its files are unchanged.`, undoText: `${folder} is back in the list.`, undo: !!row && row.status === "ok" });
    },
    trackFoundTrack(found) {
      return this.saveTracking((doc) => { doc.agents.tracked = [...new Set([...doc.agents.tracked, found.id])]; doc.agents.seen = [...new Set([...doc.agents.seen, found.id])]; },
        { message: `Tracking ${found.name}.`, undoText: `Stopped tracking ${found.name} again.` });
    },
    trackFoundLater(found) {
      return this.saveTracking((doc) => { doc.agents.seen = [...new Set([...doc.agents.seen, found.id])]; },
        { message: `${found.name} stays on What to track as Not tracked.`, undo: false });
    },
    trackReset() {
      const t = this.tracking;
      return this.saveTracking((doc) => {
        doc.agents = { chosen: false, tracked: [], seen: [], count_projects: {} };
        doc.custom_agents = []; doc.tool_groups = Object.fromEntries(TRACK_GROUPS.map((group) => [group.id, true]));
        doc.projects = { folders: t.projects.map((p) => p.path), showing: t.showing };
      }, { message: "Tracking everything found. The unreadable file was kept as a copy beside it.", undo: false });
    },
    trackDetails(id) { this.trackOpen = id; Router.go("#/settings/tracking"); },
    /* ----- Add other agent / Edit agent / Add project folder ----- */
    openTrackForm(route) {
      const t = this.tracking;
      if (!route || !t) { this.trackForm = null; return; }
      if (route === "add-project") {
        this.trackForm = { kind: "project", path: "", check: null, checking: false, show: true, saving: false, error: "" };
        return;
      }
      const editing = route.startsWith("agent:") ? t.agents.find((a) => a.id === route.slice(6) && a.kind === "custom") : null;
      if (route.startsWith("agent:") && !editing) { this.trackForm = null; return; }
      this.trackForm = { kind: "agent", id: editing ? editing.id : "", path: editing ? editing.folder : "", basePath: editing ? editing.folder : "",
        name: editing ? editing.name : "", baseName: editing ? editing.name : "", nameTouched: !!editing,
        projectFolder: editing?.project_folder || "", baseProject: editing?.project_folder || "", more: !!editing?.project_folder,
        check: null, checking: false, saving: false, error: "" };
      if (editing) this.trackCheck();
    },
    trackPathInput(value) {
      const f = this.trackForm; if (!f) return;
      f.path = value; f.check = null; f.checking = false;
      this.trackCheckSeq++; // an answer for the earlier text must not land
      clearTimeout(this.trackCheckTimer);
      this.trackCheckTimer = setTimeout(() => this.trackCheck(), 250);
    },
    async trackCheck() {
      const f = this.trackForm; if (!f) return;
      const seq = ++this.trackCheckSeq, path = f.path;
      if (!path.trim()) { f.check = null; f.checking = false; return; }
      f.checking = true;
      try {
        const res = await post("/api/tracking/check-folder",
          { path, purpose: f.kind, ignore_id: f.kind === "agent" ? (f.id || null) : null });
        if (seq !== this.trackCheckSeq || this.trackForm !== f) return;
        f.check = res;
        if (f.kind === "agent" && !f.nameTouched && res.preview?.suggested_name) f.name = res.preview.suggested_name;
      } catch {
        if (seq === this.trackCheckSeq && this.trackForm === f) f.check = { path, ok: false, problems: [{ code: "failed" }] };
      } finally { if (seq === this.trackCheckSeq && this.trackForm === f) f.checking = false; }
    },
    retryTrackCheck() {
      this.$refs.trackFolderInput?.focus();
      return this.trackCheck();
    },
    trackFormLeaveGuard(next) {
      if (this.route.page !== "tracking" || !this.route.name || !this.trackFormDirty ||
          (next.page === "tracking" && next.name === this.route.name)) return null;
      return { title: "Discard what you typed?", lines: ["What you typed here won't be saved."],
        cancel: "Keep editing", confirm: "Discard", onConfirm: () => { this.trackForm = null; Router.go(next.href); } };
    },
    trackFormCancel() {
      if (!this.trackFormDirty) { Router.go("#/settings/tracking"); return; }
      const agent = this.trackForm.kind === "agent";
      this.openDialog({ title: agent ? (this.trackForm.id ? "Discard your changes?" : "Discard this agent?") : "Discard this folder?",
        lines: ["What you typed here won't be saved."], cancel: "Keep editing", confirm: "Discard",
        onConfirm: () => { this.trackForm = null; Router.go("#/settings/tracking"); } });
    },
    async trackFormSave() {
      const f = this.trackForm;
      if (!this.trackFormReady) { if (f && f.kind === "agent") f.nameTouched = true; return; }
      const display = f.check.display || f.path.trim();
      f.saving = true; f.error = "";
      let ok;
      if (f.kind === "project") {
        ok = await this.saveTracking((doc) => {
          doc.projects.folders = [...doc.projects.folders.filter((x) => x !== display), display];
          if (f.show) doc.projects.showing = display;
        }, { rowId: "_form", message: `Added ${display}.` + (f.show ? " It's showing in the table." : ""), undoText: `${display} is no longer listed.` });
      } else {
        const name = f.name.trim().replace(/\s+/g, " "), inside = f.projectFolder.trim() || null;
        let id = f.id;
        if (!id) {
          const used = new Set(this.trackAgents.map((a) => a.id));
          const base = "custom-" + trackSlug(name);
          id = base; for (let i = 2; used.has(id); i++) id = base.slice(0, 60) + "-" + i;
        }
        ok = await this.saveTracking((doc) => {
          const entry = { id, name, folder: display, project_folder: inside };
          const at = doc.custom_agents.findIndex((c) => c.id === id);
          if (at >= 0) doc.custom_agents.splice(at, 1, entry); else doc.custom_agents.push(entry);
          doc.agents.tracked = [...new Set([...doc.agents.tracked, id])];
        }, f.id ? { rowId: "_form", message: `Saved ${name}.`, undoText: `${name}'s earlier settings are back.` }
                : { rowId: "_form", message: `Added ${name}. Its column is at the end of the table.`, undoText: `${name} was removed. Its folder is unchanged.` });
      }
      if (this.trackForm !== f) return;
      f.saving = false;
      if (ok) { this.trackForm = null; Router.go("#/settings/tracking"); }
      else f.error = this.trackingNotes._form || (this.trackingReloadNeeded ? "Reload tracking settings before trying again." : "Couldn't save. Try again.");
    },
  },
});
})();
