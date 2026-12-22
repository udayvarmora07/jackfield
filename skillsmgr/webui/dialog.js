/* The dialog machinery and the dialogs opened through it, including the create-skill dialog. */
"use strict";

(function () {
const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const { api, post, enc } = Domain;
const Router = Jack.router;
const { plural, stripFrontmatter, validName, metadataOf, MAX_NAME, MAX_DESCRIPTION, textLength } = Model;

Jack.feature({
  data() {
    return { createTemplates: [], dialog: null, opener: null };
  },
  computed: {
    createTargets() {
      if (!this.m) return [];
      const targets = this.m.agents.filter((agent) => agent.writable);
      const library = this.scopes.find((scope) => scope.id === "global");
      if (library?.exists === false && library.writable !== false && library.availability !== "read-only") {
        targets.push({ ...Model.agentMark("global", "Your library"), id: "global",
          name: "Your library", library: true, path: library.path });
      }
      return targets;
    },
    formErrors() {
      const f = this.dialog && this.dialog.form;
      if (!f) return {};
      const e = {};
      const n = f.name.trim();
      if (n && !validName(n)) e.name = `Use lowercase letters, numbers and single hyphens, up to ${MAX_NAME} characters.`;
      else if (n && this.m && (this.m.byName.get(n) || { copies: [] }).copies.some((c) => c.scope === f.scope)) e.name = "A skill with this name already exists there.";
      if (textLength(f.desc) > MAX_DESCRIPTION) e.desc = `Keep the description under ${MAX_DESCRIPTION} characters.`;
      return e;
    },
    newSkillInventoryBlocked() {
      return this.route.screen === "new" && (this.loading || !!this.loadError);
    },
    formInvalid() {
      const f = this.dialog && this.dialog.form;
      return this.newSkillInventoryBlocked || !f || !f.name.trim() || !f.desc.trim() || !!this.formErrors.name || !!this.formErrors.desc;
    },
  },
  methods: {
    openDialog(d) { this.opener = document.activeElement; this.dialog = { cancel: "Cancel", ...d }; this.$nextTick(() => { const d = (this.$refs.dlg?.$el || this.$refs.dlg); const b = d && (d.querySelector("input:not(.sr-only), select, textarea") || d.querySelector("button:not(.sr-only)")); if (b) b.focus(); }); },
    closeDialog(restoreFocus = true) {
      if (this.busy || !this.dialog) return;
      if (restoreFocus && this.dialog.createDiscard) return this.keepCreateDraft();
      if (restoreFocus && this.createDraftDirty()) return this.reviewCreateDiscard();
      this.dismissDialog(restoreFocus);
    },
    dismissDialog(restoreFocus) {
      const opener = this.opener, aiEdit = this.dialog.aiEdit;
      this.dialog = null;
      if (aiEdit) this.retireAiEdit(aiEdit.result);
      if (restoreFocus) this.$nextTick(() => { if (!this.dialog && opener?.isConnected) opener.focus(); });
    },
    async confirmDialog() {
      if(this.busy || this.dialog?.templateLoading)return;
      if (this.dialog && this.dialog.form && this.formInvalid) {
        const f = this.dialog.form;
        this.live = this.formErrors.name || this.formErrors.desc || (!f.name.trim() ? "Add a name." : "Add a description.");
        return;
      }
      const d = this.dialog;
      if (d?.recovery) return this.restoreAgentTrash(d.recovery);
      if (!d?.form) this.dialog = null;
      if (d?.onConfirm) await d.onConfirm(d);
      this.$nextTick(() => { if (!this.dialog && this.opener && this.opener.isConnected) this.opener.focus(); });
    },
    dialogKeys(e) {
      if (e.key === "Escape") { e.stopPropagation(); if (this.dialog?.aiDrawer) this.closeAiDrawer(); else this.closeDialog(); return; }
      if (e.key !== "Tab") return;
      const f = [...(this.$refs.dlg?.$el || this.$refs.dlg).querySelectorAll("button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], summary")].filter(el=>el.tabIndex!==-1&&el.offsetParent!==null);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    },

    newSkillLeaveGuard(next) {
      const draft = this.$refs.newSkill;
      if (!draft?.dirty) return null;
      return { title: "Discard this skill draft?", lines: ["The draft is still open."],
        cancel: "Keep editing", confirm: "Discard draft", onConfirm: () => { draft.finish(); Router.go(next.href); } };
    },
    createDraftDirty() {
      const d = this.dialog;
      if (!d?.formBaseline) return false;
      return !!(d.author.brief || d.author.context || d.author.revision ||
        Object.keys(d.form).some((key) => d.form[key] !== d.formBaseline[key]));
    },
    reviewCreateDiscard(href = "") {
      const prior = this.dialog.createDiscard;
      this.dialog.createDiscard = { href, focus: prior?.focus || document.activeElement?.id };
      this.$nextTick(() => this.$refs.keepCreateDraft?.focus());
    },
    keepCreateDraft() {
      const { focus } = this.dialog.createDiscard;
      this.dialog.createDiscard = null;
      this.$nextTick(() => (document.getElementById(focus) || document.getElementById("nf-name"))?.focus());
    },
    discardCreateDraft() {
      const { href } = this.dialog.createDiscard;
      this.dismissDialog(!href);
      if (href) Router.go(href);
    },
    /* ----- create, recovery, theme, help ----- */
    authorInput(estimate) {
      const { form, author } = this.dialog;
      return { scope: form.scope, name: form.name.trim(), brief: author.brief.trim(),
        context: author.context, verify: false, estimate, plan: estimate ? undefined : author.estimate?.plan };
    },
    /* Preview, then send the same inputs, for an AI request in a dialog. `state`
     * holds that request's estimate, key, result, pending and error. An answer for
     * changed inputs or a closed dialog is dropped, and `discard` retires whatever
     * the server staged for a dropped or replaced one. */
    async previewOrSend(state, estimate, { url, input, accept, discard }) {
      const d = this.dialog;
      const key = JSON.stringify(input(true));
      const current = () => this.dialog === d && key === JSON.stringify(input(true));
      state.pending = true; state.error = ""; state.needsAiService = false;
      try {
        const previous = state.result;
        state.result = null;
        if (previous && discard) {
          await discard(previous);
          if (!current()) return;
        }
        const result = await post(url, input(estimate));
        if (!current()) { await discard?.(result); return; }
        if (estimate) { state.estimate = result; state.key = key; }
        else accept(result);
      } catch (error) {
        if (this.dialog === d) { state.error = this.friendly(error.message); state.needsAiService = error.code === "ai-not-configured"; }
      } finally { state.pending = false; }
    },
    async requestAuthorDraft(estimate) {
      const d = this.dialog, a = d.author;
      if (!a.brief.trim() || a.pending) return;
      if (!estimate && JSON.stringify(this.authorInput(true)) !== a.key) {
        a.estimate = null; a.error = "Preview the request again after changing its inputs."; return;
      }
      const revision = JSON.stringify(d.form);
      await this.previewOrSend(a, estimate, { url: "/api/ai/draft-skill", input: (preview) => this.authorInput(preview),
        accept: (result) => { a.result = result; a.revision = revision; } });
    },
    useAuthorDraft() {
      const { form, author } = this.dialog;
      if (author.revision !== JSON.stringify(form) || author.key !== JSON.stringify(this.authorInput(true))) {
        author.error = "The form changed after drafting. Preview a fresh request."; return;
      }
      const draft = author.result.draft;
      Object.assign(form, { name: draft.name, desc: draft.description, body: draft.body });
      author.cases = author.result.cases || [];
      author.result = null; author.estimate = null; author.key = "";
    },
    async saveAuthorCases(d, name) {
      const prompts = d.author.cases.filter((row) => row.selected).map((row) => ({
        text: row.text, expected: row.should_trigger ? name : null,
      }));
      if (prompts.length) {
        try {
          if (window.Jackfield.lazy) await window.Jackfield.lazy.load(["ai-request.js"]);
          await window.JackfieldAi.savePromptSet(d.form.scope, prompts);
        }
        catch (error) { return "Skill created. Test cases could not be saved. " + this.friendly(error.message); }
      }
    },
    async newSkillCreated({ name, count }) {
      const visit = this.screenVisit;
      await this.refresh();
      if (visit !== this.screenVisit) return;
      const destination = this.m?.byName.has(name) ? Router.skillHref(name) : null;
      this.toast(`${name} created in ${plural(count, "place")}.`, { keepAt: destination });
      if (destination) Router.go(destination);
    },
    openCreate(prefill = {}) {
      if (this.newSkillInventoryBlocked) return;
      const first = this.createTargets.find((x) => !x.library) || this.createTargets[0];
      const target = this.createTargets.find((x) => x.id === prefill.scope);
      this.openDialog({
        title: "New skill", form: { name: prefill.name || "", desc: prefill.description || "", scope: target ? target.id : first ? first.id : "global", ...metadataOf(prefill),body:typeof prefill.body === "string" ? prefill.body : "## When to use\n\nDescribe the situations where an agent should use this skill.\n\n## Steps\n\n1. \n",template:"" }, confirm: "Create skill",
        author: { brief: "", context: "", estimate: null, key: "", result: null, revision: "", cases: [], pending: false, error: "" },
        onConfirm: async (d) => {
          const f = d.form, visit = this.screenVisit; this.busy = true;
          try {
            await post("/api/skills?scope=" + enc(f.scope), { name: f.name.trim(), description: f.desc.trim(), ...metadataOf(f), body:f.body.replaceAll("{name}",f.name.trim()) });
            this.dialog=null;
            this.$refs.newSkill?.finish();
            const warning = await this.saveAuthorCases(d, f.name.trim());
            await this.refresh();
            const destination = visit === this.screenVisit ? Router.skillHref(f.name.trim()) : null;
            if (destination) this.toast(`${f.name.trim()} created in ${this.agentOf(f.scope).name}.`, { keepAt: destination });
            if (warning) this.toast(warning, { err: true, keepAt: destination });
            if (destination) Router.go(destination);
          } catch (e) {
            if (visit !== this.screenVisit) this.toast(e.message, { err: true });
            else { d.error = this.friendly(e.message); this.live = d.error; }
          } finally { this.busy = false; }
        },
      });
      const dialog = this.dialog;
      dialog.formBaseline = { ...dialog.form };
      api("/api/templates").then((result) => {
        if (this.dialog !== dialog) return;
        this.createTemplates = result.templates || [];
        if (prefill.template && this.createTemplates.includes(prefill.template) &&
            !dialog.form.template && dialog.form.body === dialog.formBaseline.body) {
          dialog.form.template = prefill.template;
          dialog.formBaseline.template = prefill.template;
          this.loadCreateTemplate(true);
        }
      }).catch((error) => { if (this.dialog === dialog) dialog.error = "Templates unavailable: " + this.friendly(error.message); });
    },
    useDraft(draft) {
      if (!draft || typeof draft !== "object") return;
      /* On the New skill page the draft lands in its form. A draft with metadata needs the dialog's fields. */
      if (this.route.screen === "new" && this.$refs.newSkill && !Object.values(metadataOf(draft)).some(Boolean)) {
        this.closeAiPanel();
        this.$refs.newSkill.takeDraft(draft);
        return;
      }
      this.openCreate({
        scope: draft.scope, name: draft.name, description: draft.description, body: draft.body, ...metadataOf(draft),
      });
    },
    async loadCreateTemplate(initial = false) {
      const d = this.dialog;
      if (!d?.form) return;
      const { template: name, body } = d.form;
      const request = d.templateRead = (d.templateRead || 0) + 1;
      d.templateLoading = !!name;
      if (!name) return;
      const current = () => this.dialog === d && d.templateRead === request;
      try {
        const template = await api("/api/templates/" + enc(name));
        if (current() && d.form.body === body) {
          d.form.body = stripFrontmatter(template.body || "");
          if (initial) d.formBaseline.body = d.form.body;
        }
      } catch (error) {
        if (current()) d.error = this.friendly(error.message);
      } finally {
        if (current()) d.templateLoading = false;
      }
    },
  },
});
})();
