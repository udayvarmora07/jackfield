/* Editing a skill, including the AI edit and diagnosis hand-offs. */
"use strict";

(function () {
const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const { api, post, enc, discardReview } = Domain;
const Router = Jack.router;
const { plural, join, stripFrontmatter, metadataOf, MAX_DESCRIPTION, textLength } = Model;

/* A rejected request names its reason. A request that never got an answer
 * (offline, server stopped, connection dropped) cannot say whether the file
 * was written, so say that, keep the draft, and say what is safe to do next. */
function saveFailureText(error, friendly) {
  const noAnswer = !error.status && (error instanceof TypeError || /failed to fetch|networkerror|load failed/i.test(error.message || ""));
  if (!noAnswer) return friendly(error.message);
  return "Jackfield didn’t get an answer, so it can’t tell whether this was saved. Your edits are still here. "
    + "Check that Jackfield is still running, then press Save again: it checks the file first and will say if it already changed.";
}


Jack.feature({
  data() {
    return { edit: null };
  },
  computed: {
    editable() { return !!this.skill && this.skill.copies.some((c) => c.state !== "broken" && !c.readOnly); },
    canEdit() {
      return !!this.skill && this.editable && this.bodyFetchable(this.refCopy) && this.refCopy.state === "on" &&
        !this.refCopy.readOnly && this.readerUniqueScope;
    },
    editWhy() {
      const c = this.refCopy;
      if (c && c.readOnly) return this.readOnlyWhy(c);
      if (this.docWhy) return `${this.docWhy.title}. ${this.docWhy.text}`;
      /* A copy this app can show but not edit says so, instead of a button that is quietly off. */
      if (c && !this.canEdit) {
        if (c.state === "broken") return `This copy can't be read, so it can't be edited here. Use “${this.brokenAction}” below to repair it.`;
        if (c.state === "off") return "This copy is turned off. Turn it on to edit it.";
      }
      return "";
    },
    editTargets() { return this.readerTrashCopies.filter((copy) => copy.state === "on"); },
    editPlaces() {
      if (!this.skill) return new Map();
      const occupied = new Set(this.skill.squareCopies.map((copy) => copy.scope));
      const copies = new Map(this.editTargets.map((copy) => [copy.scope, copy]));
      const places = new Map();
      for (const { id: scope, path, physical_root, availability } of this.scopes) {
        const copy = copies.get(scope);
        const agent = this.m.agent(scope);
        if (!agent || (!copy && (!agent.writable || availability !== "writable" || occupied.has(scope)))) continue;
        const root = physical_root || path;
        const evidence = copy ? this.bodyKey(copy) : JSON.stringify([scope, root]);
        places.set(scope, { scope, copy, root, evidence, agent: { ...agent, path: this.homeTail(copy?.path || path) } });
      }
      return places;
    },
    editTargetChanged() {
      const draft = this.edit;
      if (!draft) return false;
      const source = this.editPlaces.get(draft.copy.scope)?.copy;
      const sourceChanged = !source || source.path !== draft.copy.path || source.hash !== draft.copy.hash;
      return draft.targets.some((scope) => this.editPlaceChanged(scope) ||
        (sourceChanged && !this.editPlaces.get(scope)?.copy));
    },
    descCount() { return this.edit ? textLength(this.edit.desc) : 0; },
    descMax: () => MAX_DESCRIPTION,
    editError() {
      if (!this.edit) return "";
      if (!this.edit.desc.trim()) return "Add a short description so agents know when to use this skill.";
      if (textLength(this.edit.desc) > MAX_DESCRIPTION) return `Keep the description under ${MAX_DESCRIPTION} characters.`;
      return "";
    },
    /* The proposals are written and tested from the saved description, so say so when the field has moved on. */
    editDescUnsaved() { return !!this.edit && this.edit.desc !== this.edit.baseDesc; },
    editDirty() { return !!this.edit && (this.edit.desc !== this.edit.baseDesc || this.edit.body !== this.edit.baseBody || JSON.stringify(this.edit.metadata)!==JSON.stringify(this.edit.baseMetadata)); },
    /* What Save will write. Every write keeps what it replaced, so the result offers Undo. */
    editSaveNote() {
      if (!this.edit) return "";
      if (this.editError) return this.editError;
      const { targets } = this.edit;
      if (!targets.length) return "Choose where to save.";
      const updates = targets.filter((scope) => this.editPlaces.get(scope)?.copy).length;
      const adds = targets.length - updates;
      const parts = [];
      if (updates) parts.push("updates " + plural(updates, "copy", "copies"));
      if (adds) parts.push("adds " + (updates ? adds : plural(adds, "copy", "copies")));
      return `Saving ${join(parts)}. You can undo it.`;
    },
    editCompare() {
      const other = (this.edit?.places || []).filter(({ scope }) => !this.editPlaceChanged(scope) && this.editPlaceDiffers(scope));
      if (!other.length) return "";
      return other.length === 1 ? `Compare ${other[0].agent.name}’s version` : "Compare the other versions";
    },
  },
  methods: {
    /* ----- editing ----- */
    async startEdit() {
      const s = this.skill, c = this.refCopy, href = this.route.href;
      if (!s || !c || !this.bodyFetchable(c)) return;
      /* The editor must never open on a body that has not loaded: read it
       * first, and abandon silently if the reader navigated away meanwhile.
       * A periodic re-read replaces `skill` with an equal-named object, so the
       * identity that matters is the name and the route, not the object. */
      await this.ensureBodies([c]);
      if (this.route.href !== href || !this.skill || this.skill.name !== s.name || this.route.page !== "skill" ||
          !this.refCopy || this.refCopy.scope !== c.scope || this.refCopy.path !== c.path || this.refCopy.hash !== c.hash) return;
      if (!this.bodyReady(c)) { this.toast(this.bodyErrorOf(c) || "The document could not be read. Try again.", { err: true }); return; }
      const body = stripFrontmatter(this.bodyOf(c).replace(/^\uFEFF/, ""));
      const metadata = metadataOf({ ...c.record, compatibility: Domain.formatCompat(c.record.compatibility),
        allowed_tools: Domain.formatTools(c.record.allowed_tools) });
      const exact = this.route.copyPath || (this.readCopyName === s.name && this.readCopyPath);
      const places = [...this.editPlaces.values()];
      this.edit = { name: s.name, desc: c.description, baseDesc: c.description, body, baseBody: body,
        metadata, baseMetadata: { ...metadata }, tab: "write", error: "",
        targets: exact ? [c.scope] : places.filter(({ copy }) => copy && copy.hash === c.hash).map(({ scope }) => scope),
        places, initialTargets: Object.fromEntries(places.map(({ scope, evidence }) => [scope, evidence])),
        copy: { path: c.path, scope: c.scope, hash: c.hash } };
      this.showSkillView("edit");
      this.$nextTick(() => { this.growArea(); const d = document.getElementById("ed-desc"); if (d) d.focus(); });
    },
    async startAiEdit() {
      if (!this.canEdit || this.docPending || this.busy || !this.tracking || this.trackingError || !this.toolGroupsOn.ai) return;
      const copy = this.refCopy;
      await this.startEdit();
      await this.$nextTick();
      if (this.route.page !== "skill" || this.route.screen !== "edit" || this.dialog ||
          !this.tracking || this.trackingError || !this.toolGroupsOn.ai ||
          this.edit?.copy.path !== copy.path || this.edit?.copy.scope !== copy.scope || this.edit?.copy.hash !== copy.hash) return;
      this.openAiEdit();
    },
    editLeaveGuard(next) {
      if (!this.editDirty || (next.page === "skill" && next.name === this.edit.name && next.screen === "edit")) return null;
      return { title: "Discard your changes?", lines: ["You have unsaved changes to “" + this.edit.name + "”."],
        cancel: "Keep editing", confirm: "Discard changes", onConfirm: () => { this.edit = null; Router.go(next.href); } };
    },
    /* "Improve with AI" under the Description: the panel proposes rewrites, and choosing one fills this field.
     * Nothing is saved until the person saves the editor, which keeps its own Undo. */
    openImproveWithAi() {
      const e = this.edit;
      if (!e || this.busy || !this.aiOn) return;
      this.openAiPanel("ai-improve", { target: { scope: e.copy.scope, name: e.name } });
    },
    openTestDescription() {
      const e = this.edit;
      if (!e || this.busy || !this.aiOn) return;
      this.openAiPanel("ai-trigger", { target: { scope: e.copy.scope, name: e.name } });
    },
    useEditedDescription(text) {
      const e = this.edit;
      if (!e || typeof text !== "string" || !text.trim()) return;
      e.desc = text.replace(/\s*\n\s*/g, " ");
      this.live = "Description filled in. Save to keep it.";
      if (this.tableNarrow) {
        this.closeAiPanel();
        this.$nextTick(() => document.getElementById("ed-desc")?.focus());
      }
    },
    openAiDiagnosis() {
      if (!this.refCopy) return;
      this.openDialog({ title: "Why didn’t this skill run?", diagnosis: this.refCopy, cancel: "Close" });
    },
    showSkillView(screen = "") {
      const href = Router.skillHref(this.route.name, screen, this.readerRouteOptions());
      const next = Router.parseRoute(href);
      this.resetScreenFeedback(next);
      this.route = next;
      this.routeAction = href;
      Router.replace(href);
      this.updatePageTitle();
    },
    async repairAiDiagnosis(prompt) {
      const dialog = this.dialog;
      await this.startEdit();
      await this.$nextTick();
      if (this.dialog === dialog && this.edit?.copy.path === dialog.diagnosis.path) this.openAiEdit(prompt);
    },
    openAiEdit(example = "") {
      const e = this.edit, area = this.$refs.edbody;
      if (!e?.copy.hash || !area || this.busy) return;
      const body = area.value;
      const start = area.selectionStart, end = area.selectionEnd;
      const selection = start < end ? [Array.from(body.slice(0, start)).length, Array.from(body.slice(0, end)).length] : null;
      this.openDialog({ title: "Edit with AI", aiEdit: {
        target: e.copy, name: e.name, body, selection, selectedText: selection ? body.slice(start, end) : "",
        instruction: "", example, estimate: null, key: "", result: null, keep: [], pending: false, error: "",
      } });
    },
    aiEditInput(estimate) {
      const a = this.dialog.aiEdit;
      return { name: a.name, scope: a.target.scope, target_path: a.target.path, document_hash: a.target.hash,
        body: a.body, selection: a.selection, instruction: a.instruction.trim(), example: a.example.trim(),
        tree_hash: estimate ? undefined : a.estimate?.tree_hash, plan: estimate ? undefined : a.estimate?.plan, estimate };
    },
    async retireAiEdit(result) {
      const review = result?.review;
      if (review?.review_state !== "pending") return;
      try { await discardReview(review.review_id); }
      catch (error) { this.toast(this.friendly(error.message), { err: true }); }
    },
    async requestAiEdit(estimate) {
      const a = this.dialog.aiEdit;
      if (a.pending || !a.instruction.trim()) return;
      if (!estimate && JSON.stringify(this.aiEditInput(true)) !== a.key) return;
      await this.previewOrSend(a, estimate, { url: "/api/ai/edit-skill", input: (preview) => this.aiEditInput(preview),
        accept: (result) => { a.result = result; a.keep = (result.hunks || []).map(h => h.id); },
        discard: (result) => this.retireAiEdit(result) });
    },
    aiEditPartial(a) { const hunks = a?.result?.hunks || []; return hunks.length > 1 && a.keep.length !== hunks.length; },
    hunkText(h) {
      const lines = (text, mark) => text ? text.replace(/\n$/, "").split("\n").map(line => mark + line) : [];
      return [...lines(h.removed, "- "), ...lines(h.added, "+ ")].join("\n");
    },
    /* Keep only the checked hunks: the server restages a fresh review from them
     * (no model call) and cancels the full proposal, so the comparison, the
     * checks and the saved edit all describe exactly what is kept. */
    async selectAiHunks() {
      const d = this.dialog, a = d?.aiEdit, review = a?.result?.review;
      if (!a || a.pending || this.busy || !this.aiEditPartial(a) || !a.keep.length || review?.review_state !== "pending") return;
      a.pending = true; a.error = "";
      try {
        const result = await post("/api/ai/edit-select", { review_id: review.review_id, body: a.body, accepted: [...a.keep] });
        if (this.dialog !== d) { await this.retireAiEdit(result); return; }
        a.result = { ...a.result, ...result };
        a.keep = (result.hunks || []).map(h => h.id);
      } catch (error) { if (this.dialog === d) a.error = this.friendly(error.message); }
      finally { a.pending = false; }
    },
    async applyAiEdit() {
      const d = this.dialog, a = d.aiEdit, e = this.edit, review = a.result?.review;
      if (!e || this.busy || a.pending || review?.review_state !== "pending" || !review.validation?.valid) return;
      if (this.aiEditPartial(a)) return;
      if (e.copy !== a.target || a.key !== JSON.stringify(this.aiEditInput(true))) return;
      this.busy = true; a.error = "";
      try {
        const committed = await post(`/api/source-updates/reviews/${enc(review.review_id)}/commit`,
          { name: a.name, scope: a.target.scope, target_path: a.target.path, approve: true });
        this.dialog = null;
        e.body = e.baseBody = a.result.proposed;
        e.targets = [a.target.scope];
        await this.refresh();
        const installed = this.editTargets.find((copy) => copy.path === a.target.path && copy.scope === a.target.scope);
        e.copy.hash = installed?.hash || "";
        if (installed) e.initialTargets[installed.scope] = this.bodyKey(installed);
        this.toast(committed.warning || "AI edit saved. The previous folder is available in Trash & backups.");
        this.$nextTick(() => { this.growArea(); this.$refs.edbody?.focus(); });
      } catch (error) { a.error = this.friendly(error.message); }
      finally { this.busy = false; }
    },
    async cancelEdit() {
      if (this.editDirty) return this.openDialog({ title: "Discard your changes?", lines: [`You have unsaved changes to “${this.edit.name}”.`], cancel: "Keep editing", confirm: "Discard changes", danger: true, onConfirm: () => { this.edit = null; this.showSkillView(); } });
      this.edit = null; this.showSkillView(); return null;
    },
    editPlaceDiffers(scope) {
      const copy = this.editPlaces.get(scope)?.copy;
      return !!copy && copy.hash !== this.edit.copy.hash;
    },
    editPlaceChanged(scope) {
      const place = this.editPlaces.get(scope);
      return !place || place.evidence !== this.edit.initialTargets[scope];
    },
    async checkEditTarget(draft, scope) {
      const record = await api(`/api/skills/${enc(draft.name)}?scope=${enc(scope)}`);
      const path = record?.physical_path || record?.path;
      const key = this.bodyKey({ name: draft.name, scope, path, hash: record?.content_hash });
      if (key !== draft.initialTargets[scope] || record.disabled || record.read_only || record.malformed) {
        throw new Error("This skill changed on disk in " + this.agentOf(scope).name + ". Your draft is still open.");
      }
    },
    editFields(draft, different) {
      const fields = {};
      if (different || draft.desc !== draft.baseDesc) fields.description = draft.desc;
      if (different || draft.body !== draft.baseBody) fields.body = draft.body;
      for (const key of Object.keys(draft.metadata)) {
        if (different || draft.metadata[key] !== draft.baseMetadata[key]) fields[key] = draft.metadata[key];
      }
      return fields;
    },
    async saveNewEditCopies(draft, places, { changed, saved, warnings }) {
      const { path, hash } = draft.copy;
      const destinations = Object.fromEntries(places.map(({ scope, root }) => [scope, root]));
      const edit = { ...this.editFields(draft, false), expected: { path, content_hash: hash }, destinations };
      const result = await post("/api/sync", {
        name: draft.name, from_scope: draft.copy.scope, to_scopes: places.map(({ scope }) => scope), edit,
      });
      const synced = new Set(result.synced);
      const failed = [];
      for (const { scope, agent } of places) {
        if (!synced.has(scope)) { failed.push(agent.name); continue; }
        changed.push(scope);
        const receipt = result.installed?.[scope];
        if (receipt?.path && receipt.tree_hash) saved.push({ scope, path: receipt.path, treeHash: receipt.tree_hash });
        if (receipt?.warning) warnings.push(this.friendly(receipt.warning));
      }
      if (failed.length) throw new Error(`Couldn’t add ${draft.name} in ${join(failed)}. Your draft is still open.`);
    },
    async saveEdit(event) {
      /* Same guard as the Save button: Ctrl/Cmd+S must not save to zero
       * targets (which discarded the edit), save nothing, or save twice. */
      const e = this.edit;
      if (!e || this.editError || this.busy || !e.targets.length || !this.editDirty || this.editTargetChanged) return;
      const additions = [...this.editPlaces.values()].filter(({ scope, copy }) => !copy && e.targets.includes(scope));
      const targets = this.editTargets.filter(({ scope }) => e.targets.includes(scope));
      if (additions.length + targets.length !== e.targets.length) return;
      const writes = targets.map((copy) => ({ scope: copy.scope, path: copy.path, hash: copy.hash,
        fields: this.editFields(e, copy.hash !== e.copy.hash) }));
      const keyboard = event?.type === "keydown" || event?.detail === 0;
      if (keyboard && document.activeElement?.closest(".jf-editor")) this.$refs.editSave?.focus();
      let stopWatching = keyboard ? this.watchFocusMovement() : null;
      let visit = this.screenVisit;
      const restoreFocus = async () => {
        if (!stopWatching) return;
        await this.$nextTick();
        const moved = stopWatching();
        stopWatching = null;
        if (!moved && visit === this.screenVisit) this.focusIfLost(document.getElementById("h1"));
      };
      this.busy = true;
      e.error = "";
      const outcome = { saved: [], changed: [], warnings: [] };
      const { saved, changed } = outcome;
      try {
        await Promise.all(writes.map(({scope}) => this.checkEditTarget(e, scope)));
        // Keep the original source available for retry if an addition fails.
        if (additions.length) await this.saveNewEditCopies(e, additions, outcome);
        for (const { scope, path, hash, fields } of writes) {
          const url = `/api/skills/${enc(e.name)}?scope=${enc(scope)}`;
          const result = await api(url, { method: "PATCH", body: JSON.stringify({ ...fields, expected: { path, content_hash: hash } }) });
          if (result?.changed === false) continue;
          changed.push(scope);
          if (result?.snapshot && result.content_hash) {
            const evidence = this.bodyKey({ name: e.name, scope, path, hash: result.content_hash });
            saved.push({ scope, snapshot: result.snapshot, evidence, path, hash: result.content_hash });
          }
        }
        const sameVisit = visit === this.screenVisit;
        this.edit = null;
        this.showSkillView();
        if (sameVisit) visit = this.screenVisit;
        this.reportEditResult(e, outcome);
        await restoreFocus();
      } catch (error) {
        e.targets = e.targets.filter((scope) => !changed.includes(scope));
        e.error = saveFailureText(error, (message) => this.friendly(message));
        this.reportEditResult(e, outcome, e.error);
      } finally {
        try { await this.refresh(); }
        finally { this.busy = false; await restoreFocus(); }
      }
    },
    reportEditResult(draft, { changed, saved, warnings }, error = "") {
      const initialTargets = Object.fromEntries(saved.map(({ scope, evidence }) => [scope, evidence]));
      const undo = saved.length ? async () => {
        const outcomes = await Promise.allSettled(saved.map(async ({ scope, snapshot, path, hash, treeHash }) => {
          const name = enc(draft.name), destination = enc(scope);
          if (treeHash) {
            const result = await api(`/api/skills/${name}?scope=${destination}`,
              { method: "DELETE", body: JSON.stringify({ expected: { path, tree_hash: treeHash } }) });
            return result?.warning;
          } else {
            await this.checkEditTarget({ name: draft.name, initialTargets }, scope);
            await post(`/api/trash/${name}?snapshot=${enc(snapshot)}&scope=${destination}`,
              { expected: { path, content_hash: hash } });
          }
        }));
        const failed = saved.filter((_, index) => outcomes[index].status === "rejected");
        const warnings = outcomes.filter(({ status, value }) => status === "fulfilled" && value).map(({ value }) => value);
        if (failed.length) warnings.push(`Check ${join(failed.map(({ scope }) => this.agentOf(scope).name))} for changes.`);
        if (warnings.length) throw new Error(warnings.join(" "));
      } : null;
      const message = changed.length ? `${draft.name} saved to ${plural(changed.length, "place")}.` : error ? "" : "No file changed.";
      const recovery = changed.length !== saved.length ? " Undo is unavailable for some saved copies." : "";
      this.toast([message + recovery, ...warnings, error].filter(Boolean).join(" "), { undo, err: !!error, focusHeading: true });
    },
    growArea() { const a = this.$refs.edbody; if (a) { a.style.height = "auto"; a.style.height = Math.max(420, a.scrollHeight + 4) + "px"; } },
    insertText(prefix) {
      const a = this.$refs.edbody; if (!a) return;
      const at = a.selectionStart, ls = this.edit.body.lastIndexOf("\n", at - 1) + 1;
      this.edit.body = this.edit.body.slice(0, ls) + prefix + this.edit.body.slice(ls);
      this.$nextTick(() => { a.focus(); a.setSelectionRange(at + prefix.length, at + prefix.length); });
    },
    wrapText(mark) {
      const a = this.$refs.edbody; if (!a) return;
      const s = a.selectionStart, e2 = a.selectionEnd, b = this.edit.body;
      this.edit.body = b.slice(0, s) + mark + b.slice(s, e2) + mark + b.slice(e2);
      this.$nextTick(() => { a.focus(); a.setSelectionRange(s + mark.length, e2 + mark.length); });
    },
  },
  updated() { if (this.edit && this.edit.tab === "write") this.growArea(); },
});
})();
