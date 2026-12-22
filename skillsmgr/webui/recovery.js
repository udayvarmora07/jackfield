/* Trash, permanent delete, backup download and import. */
"use strict";

(function () {
const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const Prefs = window.JackfieldPrefs;
const { api, post, enc, batchPlan } = Domain;
const Router = Jack.router;
const { plural, join, homePath } = Model;
const { tableKey, columnScopes } = Jack.table;

function savedLibraryDownload() {
  try {
    const record = JSON.parse(Prefs.read("lastLibraryBackup"));
    if (Number.isFinite(record?.at) && record.at > 0 && Number.isFinite(new Date(record.at).getTime()) &&
        Number.isFinite(record.size) && record.size > 0) return record;
  } catch { /* Storage can be blocked or contain an obsolete value. */ }
  return null;
}


const trashKey = (scope, path) => JSON.stringify([scope, path]);
// The empty-trash question names this many skills, then counts the rest.
const PURGE_NAMES = 5;

/* `bare` leaves the skill's name out, for its own page. */
function historyLabel(entry, bare = false) {
  const labels = { create: "Created", add: "Added", edit: "Edited", import: "Loaded",
    trash: "Moved to Trash", restore: "Restored", enable: "Turned on", disable: "Turned off",
    purge: "Deleted permanently" };
  if (entry.action.startsWith("restore --snapshot")) return "Restored a saved version" + (bare ? "" : " of " + entry.name);
  return Object.hasOwn(labels, entry.action) ? labels[entry.action] + (bare ? "" : " · " + entry.name) : "";
}

Jack.feature({
  data() {
    return { trashGen: 0, agentTrashGen: 0, trashError: "", trashLoading: false, importFull: false, importResult: null,
      exportPending: false, exportError: "", libraryDownload: savedLibraryDownload(),
      trash: [], agentTrash: [], agentTrashErrors: [], agentTrashLoading: false, restoredTrash: null,
      importFile: null, importReject: "", importError: "", importForce: false, importPlan: null, importPending: false };
  },
  computed: {
    mergedTrash() {
      const library = this.trash.map((row) => ({ ...row, scope: "global", scopeLabel: "Your library", canRestore: true }));
      const rows = [...library, ...this.agentTrash];
      const counts = new Map(), positions = new Map();
      const key = (row) => trashKey(row.scope, row.name);
      const observedDate = (row) => row.trashed_at || row.modified;
      rows.sort((a, b) => String(observedDate(b) || "").localeCompare(String(observedDate(a) || "")) ||
        a.name.localeCompare(b.name) || a.scope.localeCompare(b.scope));
      for (const row of rows) counts.set(key(row), (counts.get(key(row)) || 0) + 1);
      return rows.map((row) => {
        const position = (positions.get(key(row)) || 0) + 1;
        positions.set(key(row), position);
        const count = counts.get(key(row));
        const copyLabel = count > 1 ? `copy ${position} of ${count}` : "";
        return { ...row, copyLabel, id: trashKey(row.scope, row.trash_path),
          agent: { ...Model.agentMark(row.scope, row.scopeLabel), name: row.scopeLabel, ...(row.scope === "global" ? { mark: "SH" } : {}) },
          origin: "From " + (row.scope === "global" ? "your library" : row.scopeLabel),
          shortWhen: row.trashed_at ? this.shortDay(row.trashed_at) : row.modified ? "Changed " + this.shortDay(row.modified).replace("Today", "today") : "",
          detail: [copyLabel, row.size_bytes > 0 ? this.fmtSize(row.size_bytes) : ""].filter(Boolean).join(" · "),
          when: row.trashed_at ? this.fmtDate(row.trashed_at) : row.modified ? "Last changed " + this.fmtDate(row.modified) : "",
          restoreLabel: this.agentRestoreLabel({ ...row, copyLabel }),
        };
      });
    },
    mergedTrashErrors() {
      const library = this.trashError ? [{ scope: "global", label: "Your library", message: this.trashError }] : [];
      return library.concat(this.agentTrashErrors.map((error) => ({ ...error, label: this.agentOf(error.scope).name })));
    },
    recoveryRecent() {
      const today = new Date(), yesterday = new Date(today);
      today.setHours(0, 0, 0, 0);
      yesterday.setDate(today.getDate() - 1);
      yesterday.setHours(0, 0, 0, 0);
      const rows = this.history.flatMap((entry, index) => {
        const date = new Date(entry.at);
        if (!Number.isFinite(date.getTime()) || date < yesterday || typeof entry.action !== "string") return [];
        const text = historyLabel(entry);
        const when = date >= today ? Domain.formatDate(date, this.formatLocale, { hour: "numeric", minute: "2-digit" }) : "Yesterday";
        return text ? [{ id: entry.id || index, text, when }] : [];
      });
      if (!rows.length && this.historyLoading && !this.historyError) {
        return [{ id: "history-loading", text: "Reading recent changes…", when: "" }];
      }
      return rows;
    },
    recoveryLastDownload() {
      return this.libraryDownload ? "Last download started " + this.fmtDate(this.libraryDownload.at) +
        " · " + this.fmtSize(this.libraryDownload.size) : "";
    },
    recoveryImportResult() {
      const result = this.importResult;
      return result ? { summary: Domain.archiveImportSummary(result),
        reasons: [...(result.skipped || []), ...(result.skipped_full || [])] } : null;
    },
  },
  methods: {
    /* "Today", "21 Nov", or with the year when it is an older one. */
    shortDay(value) {
      const date = new Date(value), now = new Date();
      if (Number.isNaN(date.getTime())) return String(value);
      if (date.toDateString() === now.toDateString()) return "Today";
      const year = date.getFullYear() === now.getFullYear() ? {} : { year: "numeric" };
      return Domain.formatDate(date, this.formatLocale, { day: "numeric", month: "short", ...year });
    },
    purgeLines() {
      const names = [...new Set(this.trash.map((row) => row.name))];
      const rest = names.length - PURGE_NAMES;
      const listed = rest > 0 ? names.slice(0, PURGE_NAMES).concat(plural(rest, "more skill")) : names;
      const copies = this.trash.length > names.length ? ` (${this.trash.length} copies)` : "";
      const agents = this.agentTrash.length;
      return [`${join(listed)}${copies} will be deleted permanently.`,
        agents ? `The ${plural(agents, "item")} in agents’ own trash ${agents === 1 ? "stays" : "stay"}.`
          : "Agents’ own trash folders are not emptied."];
    },
    openTrash() {
      const s = this.skill, copies = this.readerTrashCopies;
      if (!copies.length) return;
      this.openDialog({
        title: `Move “${s.name}” to the trash?`, danger: true, confirm: "Move to trash",
        lines: ["Choose the places to remove it from. Each agent keeps its own trash folder, and every copy you remove here can be restored from Trash & backups or with Undo."],
        picks: copies.map((copy) => ({ id: copy.scope, label: this.agentOf(copy.scope).name, path: homePath(copy.path) })),
        chosen: copies.length === 1 ? [copies[0].scope] : [],
        onConfirm: async (d) => {
          this.busy = true;
          const trashed = [];
          let failure = "";
          try {
            for (const sc of d.chosen) {
              const r = await api(`/api/skills/${enc(s.name)}?scope=${enc(sc)}&purge=0`, { method: "DELETE" });
              if (!r?.trash_path) throw new Error("The trash entry could not be confirmed. Check Trash before retrying.");
              trashed.push({ scope: sc, trash_path: r.trash_path });
            }
          } catch (error) {
            failure = this.friendly(error.message);
          }
          try {
            await this.refresh();
            if (!trashed.length) { if (failure) this.toast(failure, { err: true }); return; }
            const undo = trashed.length ? async () => { for (const t of trashed) await this.restoreTrashed(s.name, t.scope, t.trash_path); } : null;
            const keepAt = this.route.page === "skill" && this.route.name === s.name &&
              !this.m.byName.get(s.name) ? "#/skills" : null;
            const places = join(trashed.map((item) => this.agentOf(item.scope).name));
            this.toast(`${s.name} moved to the trash in ${places}.${failure ? " " + failure : ""}`, { undo, keepAt, err: !!failure });
            if (keepAt) Router.go(keepAt);
          } finally { this.busy = false; }
        },
      });
    },
    historyWhat(entry) { return historyLabel(entry, true) || entry.action; },
    openPermanentDelete() {
      const skill = this.skill;
      if (!skill) return;
      this.openDialog({
        title: `Permanently delete “${skill.name}”?`, danger: true, confirm: "Delete permanently",
        lines: ["This removes the selected copies without moving them to trash."],
        strong: "There is no Undo or trash restore for this action.", permanent: { trash: this.readerTrashCopies.length > 0 },
        picks: skill.copies.filter(c => !c.readOnly && c.record.addressable !== false && c.state !== "link" && this.agentOf(c.scope).writable)
          .map(c => ({ id: c.scope, label: this.agentOf(c.scope).name, path: homePath(c.path) })),
        chosen: [],
        onConfirm: async d => {
          const visit = this.screenVisit;
          this.busy = true;
          try {
            for (const scope of d.chosen) await api(`/api/skills/${enc(skill.name)}?scope=${enc(scope)}&purge=1`, { method: "DELETE" });
            await this.refresh();
            if (visit !== this.screenVisit) return;
            const destination = !this.m.byName.get(skill.name) ? "#/skills" : null;
            this.toast("Selected copies permanently deleted.", { keepAt: destination });
            if (destination) Router.go(destination);
          } catch (e) {
            await this.refresh();
            this.toast(e.message, { err: true });
          } finally { this.busy = false; }
        },
      });
    },

    async loadTrash() {
      const gen = ++this.trashGen;
      this.trashLoading = true;
      try {
        const rows = await api("/api/trash");
        if (!Array.isArray(rows)) throw new Error("The library trash list could not be read.");
        if (gen !== this.trashGen) return;
        this.trash = rows; this.trashError = "";
      } catch (e) { if (gen === this.trashGen) this.trashError = this.friendly(e.message); }
      finally { if (gen === this.trashGen) this.trashLoading = false; }
    },
    /* Both Recovery rows and Undo address the listed trash entry. */
    restoreTrashed(name, scope, trashPath) {
      const url = `/api/trash/${enc(name)}?scope=${enc(scope || "global")}`;
      return post(url, trashPath ? { trash_path: trashPath } : undefined);
    },
    async loadAgentTrash() {
      const gen = ++this.agentTrashGen;
      const agents = (this.m ? this.m.agents : []).filter((a) => !a.library);
      this.agentTrashLoading = true;
      const rows = [], errors = [];
      await Promise.all(agents.map(async (a) => {
        try {
          const list = await api("/api/trash?scope=" + enc(a.id));
          if (!Array.isArray(list)) throw new Error("This trash list could not be read.");
          for (const row of list) rows.push({ ...row, scope: a.id, scopeLabel: a.name, canRestore: a.writable });
        } catch (e) { errors.push({ scope: a.id, message: this.friendly(e.message) }); }
      }));
      if (gen !== this.agentTrashGen) return;
      errors.sort((a, b) => a.scope.localeCompare(b.scope));
      this.agentTrash = rows; this.agentTrashErrors = errors; this.agentTrashLoading = false;
    },
    async retryTrash() {
      if (this.trashLoading || this.agentTrashLoading) return;
      await Promise.all([this.loadTrash(), this.loadAgentTrash()]);
      if (!this.mergedTrashErrors.length && this.route.page === "recovery") document.getElementById("rec-trash")?.focus();
    },
    agentRestoreLabel(row) {
      const target = `Review restore for ${row.name} in ${row.scopeLabel}`;
      return row.copyLabel ? `${target}, ${row.copyLabel}` : target;
    },
    reviewTrashRow(id) {
      const row = this.mergedTrash.find((item) => item.id === id);
      if (!row?.canRestore || !row.trash_path || this.busy) return;
      this.openDialog({
        title: `Restore ${row.name}?`,
        recovery: row,
        confirm: "Restore folder",
        error: "",
      });
    },
    async restoreAgentTrash(t) {
      if (this.busy) return;
      const dialog = this.dialog, visit = this.screenVisit;
      this.busy = true;
      try {
        const result = await this.restoreTrashed(t.name, t.scope, t.trash_path);
        if (this.dialog === dialog) this.dialog = null;
        await this.refresh();
        if (visit === this.screenVisit) {
          this.restoredTrash = this.confirmRestoredTrash(t, result);
          document.getElementById("rec-trash")?.focus();
        }
      } catch (e) {
        if (this.dialog === dialog) {
          dialog.error = this.friendly(e.message);
          this.$nextTick(() => this.$refs.restoreError?.focus());
        } else this.toast(e.message, { err: true });
      } finally { this.busy = false; }
    },
    confirmRestoredTrash(row, result) {
      const skill = this.loadError ? null : this.m?.byName.get(row.name);
      const path = result?.path;
      const copies = skill?.squareCopies.filter((copy) => copy.scope === row.scope && (!path || copy.path === path)) || [];
      if (copies.length !== 1) return { name: row.name, scopeLabel: row.scopeLabel, status: "unknown",
        message: "The restore finished. Refresh files to check the restored copy." };
      const [copy] = copies;
      const column = this.tableColumns.find((place) => columnScopes(place).includes(row.scope));
      const status = column ? Model.squareStatus(skill, column, null, this.tableColumns)
        : copy.state === "broken" ? "unreadable" : ["on", "off"].includes(copy.state) ? copy.state : "unknown";
      const href = Router.skillHref(row.name, "", { scope: row.scope, copy: copy.path,
        sel: column ? tableKey(row.name, column.id) : undefined });
      return { name: row.name, scopeLabel: row.scopeLabel, status, href, message: `${row.name} restored to ${row.scopeLabel}.` };
    },
    /* A reviewed batch removal reports the trash path of every copy it moved;
     * the toast keeps those exact paths so Undo restores each one it removed. */
    removedBatch(items) {
      const entries = (items || []).filter((i) => i && i.trash_path);
      if (!entries.length) return;
      this.toast(`${plural(entries.length, "copy", "copies")} moved to the trash.`, {
        undo: async () => { for (const e of entries) await this.restoreTrashed(e.name, e.scope, e.trash_path); },
      });
    },
    switchedBatch({ operation, copies }) {
      const off = operation === "disable";
      this.toast(`Turned ${off ? "off" : "on"} ${plural(copies.length, "copy", "copies")}.`, {
        undo: async () => {
          const flip = async (targets) => {
            const back = await batchPlan({ operation: off ? "enable" : "disable", targets, to_scopes: [], force: false });
            return ((await back.execute()).results || []).filter((item) => item.status !== "ok")
              .map((item) => item.error || "It could not be changed back.");
          };
          let failed = [];
          try { failed = await flip(copies); }
          catch (_) {
            // A copy that has since gone refuses the whole plan; one at a time changes back the rest.
            for (const copy of copies) {
              try { failed.push(...await flip([copy])); } catch (e) { failed.push(e.message); }
            }
          }
          if (failed.length) throw new Error(`${failed.length} of ${copies.length} could not be changed back: ${failed[0]}`);
        },
      });
    },
    openPurge() {
      if (this.busy || this.trashLoading || this.trashError || !this.trash.length) return;
      this.exportError = "";
      this.openDialog({ title: "Empty library trash?", danger: true, confirm: "Delete permanently", cancel: "Keep them",
        lines: this.purgeLines(), safe: "This can’t be undone.", offerDownload: true,
        onConfirm: async () => {
          this.busy = true;
          try {
            await post("/api/trash/purge");
            await this.refresh();
            this.toast("Library trash emptied.");
          } catch (e) { this.toast(e.message, { err: true }); }
          finally { this.busy = false; }
        } });
    },
    async exportBackup(full) {
      if (this.busy) return;
      const visit = this.screenVisit;
      this.busy = true; this.exportPending = true; this.exportError = "";
      try {
        const { blob, filename } = await Domain.apiBlob("/api/export" + (full ? "?full=1" : ""));
        Domain.saveBlob(blob, filename || "skills-backup.tar.gz");
        if (blob.size > 0) {
          this.libraryDownload = { at: Date.now(), size: blob.size };
          // When storage is blocked the current page can still show the observed download.
          Prefs.write("lastLibraryBackup", JSON.stringify(this.libraryDownload));
        }
        if (visit === this.screenVisit) this.toast("Backup download started.");
      } catch (e) {
        const error = Domain.archiveDownloadError(e);
        if (visit === this.screenVisit && this.route.page === "recovery") this.exportError = error;
        else this.toast(error, { err: true });
      } finally { this.busy = false; this.exportPending = false; }
    },
    /* The picker filters by `accept`; a dropped file is not, so check its name.
     * The server still decides whether the bytes are a real archive. */
    pickImport(list) {
      if (this.busy) return;
      const file = (list && list[0]) || null;
      this.clearImportReview();
      if (file && !/\.(tar\.gz|tgz|tar|zip)$/i.test(file.name)) { this.importFile = null; this.importReject = `${file.name} is not a backup file. Choose a .tar.gz, .tgz, .tar or .zip file.`; return; }
      this.importReject = ""; this.importFile = file;
    },
    leaveRecovery() {
      this.restoredTrash = null;
      this.importFile = null;
      this.importReject = "";
      this.exportError = "";
      this.clearImportReview();
    },
    clearImportReview() {
      this.importPlan = null;
      this.importError = "";
      this.importResult = null;
    },
    changeImportOption(key, value) {
      if (this.busy) return;
      this[key] = value;
      this.clearImportReview();
    },
    archiveImportRequest(file, review) {
      const query = new URLSearchParams({
        filename: file.name, force: this.importForce ? "1" : "0", full: this.importFull ? "1" : "0", ...review,
      });
      return api("/api/import?" + query, { method: "PUT", body: file });
    },
    async previewImport() {
      const file = this.importFile, visit = this.screenVisit;
      if (!file || this.busy) return;
      this.clearImportReview();
      this.busy = true; this.importPending = true;
      try {
        const plan = await this.archiveImportRequest(file, { preview: "1" });
        if (visit !== this.screenVisit) return;
        if (!Domain.archiveImportPlanValid(plan)) throw new Error("Sneck could not read the backup preview.");
        this.importPlan = plan;
      } catch (e) { if (visit === this.screenVisit) this.importError = this.friendly(e.message); }
      finally { this.busy = false; this.importPending = false; }
    },
    async doImport() {
      const file = this.importFile, plan = this.importPlan, visit = this.screenVisit;
      if (!file || !Domain.archiveImportHasChanges(plan) || this.busy) return;
      this.busy = true; this.importPending = true;
      this.importError = ""; this.importResult = null;
      try {
        const r = await this.archiveImportRequest(file, { plan_id: plan.plan_id });
        if (visit === this.screenVisit) {
          this.importPlan = null;
          this.importResult = r;
          this.live = Domain.archiveImportSummary(r);
          this.importFile = null;
          const input = document.getElementById("imp-file"); if (input) input.value = "";
        }
        await this.refresh();
      } catch (e) {
        if (visit === this.screenVisit) { this.importPlan = null; this.importError = this.friendly(e.message); }
        else this.toast(e.message, { err: true });
      }
      finally { this.busy = false; this.importPending = false; }
    },
  },
});
})();
