/* What to track: agents, project folders and tool groups. */
"use strict";

(function () {
const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const { api } = Domain;
const { markRaw } = Vue;
const Router = Jack.router;
const { plural } = Model;

/* ---------- What to track (agent tracking) ----------
 * The server filters every route by tracking.json; this mixin only reads the
 * report, writes the whole document back (PUT /api/tracking, revision-checked)
 * and offers Undo by putting the previous document back. Nothing on disk
 * outside tracking.json ever changes from here. */
const TRACK_GROUPS = [
  { id: "add-skills", key: "add", name: "Add skills", text: "Install skills, make profiles and templates, or update a copy from a folder." },
  { id: "check-setup", key: "inspect", name: "Check my setup", text: "Run quality checks, see where agents look, and diagnose library problems." },
  { id: "ai-assist", key: "ai", name: "AI assist", text: "Write, test, shorten and check skills with your AI service." },
];
const TRACK_RESERVED = ["shared folder", "global", "your library"];
const trackClone = (value) => JSON.parse(JSON.stringify(value));
const trackSlug = (name) => String(name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "agent";
Jack.feature({
  data() {
    return { tracking: null, trackingError: "", trackingNotes: {}, trackOpen: "", trackBrokenSeen: false,
      trackForm: null, trackCheckSeq: 0, trackSeq: 0, trackFailSeq: 0 };
  },
  computed: {
    trackGroups() { return TRACK_GROUPS; },
    trackAgents() { return this.tracking ? this.tracking.agents : []; },
    trackTrackedCount() { return this.trackAgents.filter((a) => a.tracked).length; },
    trackSummary() {
      const t = this.tracking; if (!t) return "";
      const s = t.summary;
      return `Tracking ${s.agents_tracked} of ${plural(s.agents_total, "agent")} · ${plural(s.project_folders, "project folder")} · ${s.tool_groups_on} of 3 tool groups on`;
    },
    trackSettingsLine() {
      const t = this.tracking; if (!t) return "";
      const s = t.summary;
      return `${plural(s.agents_tracked, "agent")}, ${plural(s.project_folders, "project folder")}, ${s.tool_groups_on === 3 ? "3 tool groups" : s.tool_groups_on + " of 3 tool groups"}`;
    },
    toolGroupsOn() {
      const on = this.tracking ? this.tracking.tool_groups : {};
      return Object.fromEntries(TRACK_GROUPS.map((g) => [g.key, on[g.id] !== false]));
    },
    trackNewlyFound() { return this.tracking && this.tracking.newly_found.length ? this.tracking.newly_found[0] : null; },
    trackShowing() {
      const t = this.tracking; if (!t || !t.showing) return null;
      return t.projects.find((p) => p.path === t.showing) || { path: t.showing, status: "missing" };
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
    trackFormReady() {
      const f = this.trackForm; if (!f || f.saving) return false;
      if (!f.check || f.check.path !== f.path || !f.check.ok) return false;
      if (f.kind === "agent") return !!f.name.trim() && !this.trackNameError && !this.trackFolderInsideError;
      return true;
    },
  },
  methods: {
    async loadTracking() {
      /* A slower read must never replace a newer read or a save's answer. */
      const seq = ++this.trackSeq;
      try { const res = await api("/api/tracking"); if (seq !== this.trackSeq) return; this.tracking = markRaw(res); this.trackingError = ""; }
      catch (e) { if (seq === this.trackSeq) this.trackingError = this.friendly(e.message); return; }
      if (this.route.page === "tracking" && this.route.name && !this.trackForm) this.openTrackForm(this.route.name);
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
      const res = await api("/api/tracking", { method: "PUT", body: JSON.stringify(doc) });
      this.trackSeq++;
      this.tracking = markRaw(res);
      return res;
    },
    /* One change, saved at once, with Undo. `rowId` places a failure next to
     * the row that caused it instead of a toast far away. */
    async saveTracking(change, { message, undoText, rowId = "", undo = true } = {}) {
      if (!this.tracking || this.busy) return false;
      const before = trackClone(this.tracking.settings);
      const doc = this.trackDocument();
      change(doc);
      this.busy = true;
      this.trackingNotes = { ...this.trackingNotes, [rowId || "_"]: "" };
      let saved;
      try {
        saved = await this.putTracking(doc);
        await this.refresh();
      } catch (e) {
        const text = this.friendly(e.message);
        await this.loadTracking();
        this.trackFailSeq++; // re-render switches and radios the browser already flipped
        if (rowId && this.route.page === "tracking") this.trackingNotes = { ...this.trackingNotes, [rowId]: text }; else this.toast(text, { err: true });
        return false;
      } finally { this.busy = false; }
      /* Undo puts a whole earlier document back, so only the latest change may
       * offer it: an older Undo would also revert every change made since. */
      this.toasts.filter((note) => note.trackingUndo).forEach((note) => this.dismissToast(note));
      if (message) this.toast(message, undo ? { undoText: undoText || "Undone.", trackingUndo: true,
        undoAt: rowId === "_form" ? "#/settings/tracking" : null, undo: async () => {
        await this.putTracking({ ...before, revision: saved.revision });
      } } : {});
      return true;
    },
    trackStatus(a) {
      if (a.folder_status === "missing") return a.kind === "custom" ? "Folder missing: not shown in the table" : "Not found: nothing to show yet";
      if (a.folder_status === "not-a-folder") return "That path isn't a folder: not shown in the table";
      if (a.folder_status === "unreadable") return "Its folder can't be read";
      if (a.folder_status === "outside-home") return "Its folder is outside your home folder: not shown";
      const n = a.skill_count == null ? "" : " · " + plural(a.skill_count, "skill");
      return (a.tracked ? "Tracked" : "Found") + n + (a.tracked ? "" : " · Not tracked");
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
        doc.custom_agents = []; doc.tool_groups = { "add-skills": true, "check-setup": true, "ai-assist": true };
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
        const res = await api("/api/tracking/check-folder", { method: "POST",
          body: JSON.stringify({ path, purpose: f.kind, ignore_id: f.kind === "agent" ? (f.id || null) : null }) });
        if (seq !== this.trackCheckSeq || this.trackForm !== f) return;
        f.check = res;
        if (f.kind === "agent" && !f.nameTouched && res.preview?.suggested_name) f.name = res.preview.suggested_name;
      } catch (e) {
        if (seq === this.trackCheckSeq && this.trackForm === f) f.check = { path, ok: false, problems: [{ code: "failed", message: this.friendly(e.message) }] };
      } finally { if (seq === this.trackCheckSeq && this.trackForm === f) f.checking = false; }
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
      else f.error = this.trackingNotes._form || "Couldn't save. Try again.";
    },
  },
});
})();
