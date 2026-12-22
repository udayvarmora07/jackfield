/* The creation form previews the same document the existing create API writes. */
"use strict";

window.Jackfield.register((app) => {
  const { api, enc } = window.SkillManagerDomain;
  const { validName, homePath, stripFrontmatter, NAME_RE, MAX_NAME, MAX_DESCRIPTION, textLength } = window.SkillsV2Model;
  const layouts = [
    { title: "Blank", hint: "Just a title", icon: "<path d=\"M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z\"/><path d=\"M14 2v5a1 1 0 0 0 1 1h5\"/>", body: "# {name}\n" },
    { title: "Step by step", hint: "A Steps list", icon: "<path d=\"M11 5h10\"/><path d=\"M11 12h10\"/><path d=\"M11 19h10\"/><path d=\"M4 4h1v5\"/><path d=\"M4 9h2\"/><path d=\"M6.5 20H3.4c0-1 2.6-1.925 2.6-3.5a1.5 1.5 0 0 0-2.6-1.02\"/>", body: "# {name}\n\n## Steps\n\n1. \n" },
    { title: "Checklist", hint: "Boxes to tick off", icon: "<path d=\"M13 5h8\"/><path d=\"M13 12h8\"/><path d=\"M13 19h8\"/><path d=\"m3 17 2 2 4-4\"/><path d=\"m3 7 2 2 4-4\"/>", body: "# {name}\n\n## Checklist\n\n- [ ] \n" },
  ];
  const UNFINISHED = "(Finish this sentence before you save"; // written by rule_sections.build_draft
  const emptyForm = () => ({ name: "", description: "", body: layouts[0].body, template: "", layout: "Blank", drafted: false });

  app.component("jf-new-skill", {
    props: { agents: Array, scopes: Array, records: Array, template: String, friendly: Function, loading: Boolean, inventoryError: String, refreshInventory: Function, aiOn: Boolean, draftOpen: Boolean, handoff: Object },
    emits: ["created", "ai", "describe", "write", "handoff-taken"],
    data: () => ({ form: emptyForm(), selected: [], baseline: "", templates: [], templateGeneration: 0,
      templateLoading: false, previewGeneration: 0, previewTimer: null, preview: null, previewError: "",
      writing: false, checkingPlaces: false, outcomes: new Map(), removedWarnings: new Map(), submitError: "", placeStatus: "", finished: false,
      starterBody: layouts[0].body, pendingStarter: null, pendingDraft: null }),
    computed: {
      name() { return this.form.name.trim(); },
      dirty() { return !this.finished && !!this.baseline && this.draftKey() !== this.baseline; },
      fixedName() {
        return this.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, MAX_NAME).replace(/-+$/, "");
      },
      rules() {
        return [
          { text: "Lowercase letters, numbers and hyphens", pass: /^[a-z0-9-]+$/.test(this.name) },
          { text: "Single hyphens between words", pass: NAME_RE.test(this.name) },
          { text: `${MAX_NAME} characters or fewer`, pass: !!this.name && this.name.length <= MAX_NAME },
        ];
      },
      descriptionMax: () => MAX_DESCRIPTION.toLocaleString("en-US"),
      descriptionLength() { return textLength(this.form.description.trim()); },
      existing() { return new Set(this.records.filter((record) => record.name === this.name).map((record) => record.scope)); },
      results() { return this.outcomes.get(this.name) || new Map(); },
      hasFailedPlaces() { return [...this.results].some(([id, result]) => result.error || (result.removed && (this.scopes.some((scope) => scope.id === id && (scope.exists !== false || scope.availability !== "missing")) || this.agents.some((agent) => agent.id === id)))); },
      removedPlaces() { return this.removedWarnings.get(this.name) || []; },
      hasOccupiedPlaces() { return [...this.results.values()].some((result) => result.occupied); },
      places() {
        return this.agents.map((agent) => ({ ...agent, existing: this.existing.has(agent.id), outcome: this.results.get(agent.id),
          path: this.scopes.find((scope) => scope.id === agent.id)?.path || agent.path }));
      },
      targets() { return this.places.filter((place) => this.selected.includes(place.id) && !place.existing && !place.outcome); },
      /* {name} is a placeholder in starters and templates. Drafted text is saved as it was written. */
      payload() {
        if (!validName(this.name) || !this.descriptionLength || this.descriptionLength > MAX_DESCRIPTION || this.templateLoading) return null;
        return { name: this.name, description: this.form.description.trim(), body: this.form.drafted ? this.form.body : this.form.body.replaceAll("{name}", this.name) };
      },
      payloadKey() { return this.payload ? JSON.stringify(this.payload) : ""; },
      /* A drafted section arrives with a description that asks to be finished. Agents would read that text as is. */
      unfinished() { return this.form.drafted && this.form.description.includes(UNFINISHED); },
      ready() { return !this.loading && !this.unfinished && !this.inventoryError && !this.writing && !this.checkingPlaces && !this.pendingStarter && !this.pendingDraft && this.targets.length > 0 && this.preview?.key === this.payloadKey; },
      submitLabel() {
        if (this.writing) return "Creating…";
        if (this.unfinished) return "Finish the description first";
        const count = this.targets.length;
        return count ? "Create in " + count + (count === 1 ? " place" : " places") : "Create";
      },
      /* How this skill will read in the Skills table, place by place. */
      rowPlaces() {
        return this.places.map((place) => {
          if (place.existing || place.outcome?.created) return { ...place, state: "on", word: place.existing ? "Already here" : "Created" };
          const adding = this.selected.includes(place.id) && !place.outcome;
          return { ...place, state: adding ? "on" : "missing", word: adding ? "Will be added" : "Not here" };
        });
      },
      skillHref() { return window.Jackfield.router.skillHref(this.name); },
      canOpen() { return this.existing.size > 0 || [...this.results.values()].some((result) => result.created); },
    },
    watch: { payloadKey() { this.queuePreview(); }, name() { this.placeStatus = ""; } },
    mounted() {
      const first = this.agents.find((agent) => !agent.library) || this.agents[0];
      this.selected = first ? [first.id] : [];
      this.baseline = this.draftKey();
      this.$refs.name.focus();
      this.loadTemplates();
      if (this.handoff) this.takeHandoff();
    },
    beforeUnmount() { this.previewGeneration++; this.templateGeneration++; clearTimeout(this.previewTimer); },
    methods: {
      draftKey() { return JSON.stringify([this.form, this.selected]); },
      finish() { this.finished = true; },
      cancel() { window.Jackfield.router.go("#/skills"); },
      async loadTemplates() {
        const generation = this.templateGeneration;
        const body = this.form.body;
        try {
          const result = await api("/api/templates");
          if (!this.$refs.name) return;
          this.templates = result.templates || [];
          if (generation === this.templateGeneration && this.template && this.templates.includes(this.template) && body === this.form.body) {
            const pristine = !this.dirty;
            this.form.template = this.template;
            await this.readTemplate(this.template, pristine);
          }
        } catch { if (generation === this.templateGeneration) this.submitError = "Stored templates couldn’t be read."; }
      },
      writeMyself() {
        this.$emit("write");
        this.$nextTick(() => this.$refs.name.focus());
      },
      /* A section drafted on Rules to skills arrives in memory; the form is fresh, so it fills at once. */
      takeHandoff() {
        const draft = this.handoff;
        this.$emit("handoff-taken");
        if (draft && typeof draft.name === "string") this.applyDraft({ name: draft.name, description: draft.description || "", body: draft.body || "" });
      },
      /* A draft from the AI panel fills this form; typed text is replaced only after a yes. */
      takeDraft(draft) {
        if (this.form.name || this.form.description || this.form.body !== this.starterBody) {
          this.pendingDraft = draft;
          this.$nextTick(() => this.$refs.keepTyped.focus());
        } else this.applyDraft(draft);
      },
      keepTyped() {
        this.pendingDraft = null;
        this.$nextTick(() => this.$refs.name.focus());
      },
      applyDraft(draft) {
        this.templateGeneration++;
        this.templateLoading = false;
        this.pendingStarter = this.pendingDraft = null;
        Object.assign(this.form, { name: draft.name, description: draft.description, body: draft.body, template: "", layout: "", drafted: true });
        this.$nextTick(() => this.$refs.name.focus());
      },
      chooseStarter(starter) {
        this.templateGeneration++;
        this.templateLoading = false;
        if (starter.template === "") {
          this.form.template = "";
          this.pendingStarter = null;
          return;
        }
        if (this.form.body !== this.starterBody) {
          this.pendingStarter = starter;
          this.$nextTick(() => this.$refs.keepInstructions.focus());
        } else this.applyStarter(starter);
      },
      keepInstructions() {
        this.pendingStarter = null;
        this.$nextTick(() => this.$refs.body.focus());
      },
      applyStarter(starter) {
        this.pendingStarter = null;
        if (starter.template !== undefined) {
          this.readTemplate(starter.template);
          return;
        }
        this.templateGeneration++;
        this.templateLoading = false;
        Object.assign(this.form, { layout: starter.title, template: "", body: starter.body, drafted: false });
        this.starterBody = starter.body;
      },
      async readTemplate(name, setBaseline = false) {
        const generation = ++this.templateGeneration;
        const before = this.form.body, draft = this.draftKey();
        this.templateLoading = !!name;
        if (!name) return;
        try {
          const result = await api("/api/templates/" + enc(name));
          if (generation !== this.templateGeneration || before !== this.form.body) return;
          const pristine = setBaseline && draft === this.draftKey();
          this.form.template = name;
          this.form.layout = "";
          this.form.drafted = false;
          this.form.body = stripFrontmatter(result.body || "");
          this.starterBody = this.form.body;
          if (pristine) this.baseline = this.draftKey();
        } catch { if (generation === this.templateGeneration) this.submitError = "This template couldn’t be read."; }
        finally { if (generation === this.templateGeneration) this.templateLoading = false; }
      },
      queuePreview() {
        const generation = ++this.previewGeneration;
        clearTimeout(this.previewTimer);
        this.preview = null;
        this.previewError = "";
        const key = this.payloadKey;
        if (key) this.previewTimer = setTimeout(() => this.readPreview(generation, key), 180);
      },
      async readPreview(generation, key) {
        try {
          const result = await api("/api/skills?preview=1", { method: "POST", body: key });
          if (generation !== this.previewGeneration) return;
          if (typeof result?.content !== "string") throw new Error("The preview returned no file text.");
          this.preview = { key, content: result.content };
        } catch (error) { if (generation === this.previewGeneration) this.previewError = this.friendly(error.message); }
      },
      async checkFailedPlaces() {
        if (this.loading || this.writing || this.checkingPlaces || !(this.hasFailedPlaces || this.hasOccupiedPlaces)) return;
        const name = this.name;
        this.checkingPlaces = true;
        try {
          const refreshed = await this.refreshInventory({ fresh: true });
          await this.$nextTick();
          if (!this.$refs.name || this.name !== name) return;
          if (!refreshed || this.loading || this.inventoryError) {
            this.submitError = "Couldn’t check failed places. Check the connection and try again.";
            return;
          }
          // A failed scope may now point at a different folder. Check that
          // current destination before allowing the selected copy to be retried.
          const places = this.places.filter((place) => !place.outcome?.created && place.path && place.outcome);
          const checked = await Promise.all(places.map((place) => this.checkPlace(name, place)));
          if (!this.$refs.name || this.name !== name || this.loading || this.inventoryError) return;
          const results = new Map(this.results), paths = new Map(this.places.map((place) => [place.id, place.path]));
          const scopeIds = new Set(this.scopes.filter((scope) => scope.exists !== false || scope.availability !== "missing" || paths.has(scope.id)).map((scope) => scope.id));
          const warnings = [...(this.removedWarnings.get(name) || [])];
          for (const [id, result] of results) {
            if (result.error && !scopeIds.has(id)) {
              if (!warnings.some((warning) => warning.id === id && warning.path === result.path)) warnings.push({ id, path: result.path });
              results.set(id, { removed: true, path: result.path });
            }
          }
          this.removedWarnings.set(name, warnings);
          places.forEach((place, index) => {
            if (paths.get(place.id) !== place.path) return;
            if (checked[index]) results.set(place.id, checked[index]);
            else results.delete(place.id);
          });
          const active = document.activeElement;
          const focusedCheck = active === this.$refs.checkPlaces || active === this.$refs.recheckPlaces;
          this.outcomes.set(name, results);
          if (this.hasFailedPlaces) {
            this.submitError = "Some places are still unavailable. Check their folders or choose another place.";
            return;
          }
          this.submitError = "";
          this.placeStatus = this.targets.length ? "Places checked. Review the preview before creating the remaining copies."
            : "Places checked. The checked folders already contain an entry with this name.";
          if (focusedCheck) this.$nextTick(() => {
            if (document.activeElement === document.body) this.$refs.placeNotice?.focus();
          });
        } finally { this.checkingPlaces = false; }
      },
      async checkPlace(name, place) {
        // Scoped reads avoid treating an incomplete inventory as proof of absence.
        try {
          const target = await api("/api/skills/" + enc(name) + "?scope=" + enc(place.id) + "&view=create-place", { fresh: true });
          if (target?.path !== place.path || typeof target.occupied !== "boolean") return place.outcome;
          return place.existing || target.occupied ? { occupied: true, path: place.path } : null;
        } catch (error) { return { ...place.outcome, error: this.friendly(error.message) }; }
      },
      async create() {
        if (!this.ready) return;
        const name = this.name, body = this.payloadKey, targets = [...this.targets];
        const results = new Map(this.results);
        this.writing = true;
        this.submitError = "";
        this.placeStatus = "";
        try {
          for (const place of targets) {
            try {
              const created = await api("/api/skills?scope=" + enc(place.id), { method: "POST", body });
              if (created?.name !== name) throw new Error("The response couldn’t confirm the new file.");
              results.set(place.id, { created: true });
            } catch (error) { results.set(place.id, { error: this.friendly(error.message), path: place.path }); }
            this.outcomes.set(name, new Map(results));
          }
        } finally { this.writing = false; }
        if ([...results.values()].every((result) => !result.error)) {
          this.finish();
          this.$emit("created", { name, count: targets.length });
        } else {
          this.submitError = "Some places couldn’t be confirmed. Check those places before trying again.";
          this.refreshInventory();
        }
      },
      openSkill(event) {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        this.finish();
      },
    },
    template: `<div class="jf-skill-reader jf-create">
      <header class="jf-reader-heading"><div class="jf-reader-title">
        <nav aria-label="Breadcrumb"><a href="#/skills">Skills</a><span aria-hidden="true">/</span><span aria-current="page">New skill</span></nav>
        <h1 id="h1" tabindex="-1">New skill</h1>
        <p v-if="aiOn" class="jf-create-intro">Write it yourself, or describe it in a sentence and let your AI service draft it. Both end in the same form, and nothing is created until you press Create.</p>
      </div></header>
      <div class="jf-reader-body">
        <form id="jf-create-form" class="jf-reader-document" @submit.prevent="create">
          <fieldset :disabled="writing">
            <div v-if="aiOn" class="jf-create-start" role="group" aria-label="How do you want to start?">
              <button type="button" class="sm-btn" :aria-pressed="!draftOpen" @click="writeMyself">
                <strong>Write it yourself</strong><small>Start from the built-in default or one of your templates.</small></button>
              <button type="button" class="sm-btn" :aria-pressed="draftOpen" :disabled="loading || !!inventoryError" @click="$emit('describe')">
                <strong>Describe it, and AI drafts it</strong><small>A sentence or two is enough. You check the draft before anything is created.</small></button>
            </div>
            <div v-if="pendingDraft" class="jf-create-confirm" role="group" aria-label="Use the AI draft?">
              <p>Replace what you typed with the AI draft?</p>
              <button ref="keepTyped" type="button" class="sm-btn sm-btn--accent" @click="keepTyped">Keep what I typed</button>
              <button type="button" class="sm-btn" @click="applyDraft(pendingDraft)">Use the draft</button>
            </div>
            <label class="sm-label" for="nf-name">Name</label>
            <p class="sm-hint" id="jf-create-name-hint">The folder name every agent sees, like <b>explain-code</b>.</p>
            <input class="field" ref="name" id="nf-name" v-model="form.name" autocomplete="off" spellcheck="false"
              :aria-invalid="name && !payload && !rules.every(rule => rule.pass) ? 'true' : null" aria-describedby="jf-create-name-hint jf-create-rules">
            <ul id="jf-create-rules" class="jf-create-rules"><li v-for="rule in rules" :key="rule.text" :class="['sm-rule', name ? (rule.pass ? 'is-ok' : 'is-fail') : '']">
              <ic :name="!name ? 'dash' : rule.pass ? 'check' : 'close'" cls="i-s"></ic><span v-if="name" class="sr-only">{{ rule.pass ? 'Pass: ' : 'Needs change: ' }}</span>{{ rule.text }}
            </li></ul>
            <button v-if="fixedName && fixedName !== name" type="button" class="sm-btn" @click="form.name = fixedName">Use {{ fixedName }}</button>
            <p v-if="canOpen" class="sm-hint" role="status">A copy is already present. <a :href="skillHref" @click="openSkill">Open it</a></p>
            <label class="sm-label" for="nf-desc">What it does and when to use it</label>
            <p class="sm-hint" id="jf-create-desc-hint">Agents read this to decide when to pick the skill.</p>
            <textarea class="sm-textarea" id="nf-desc" v-model="form.description" rows="3" aria-describedby="jf-create-desc-hint jf-create-count"></textarea>
            <p id="jf-create-count" class="sm-hint">{{ descriptionLength }} of {{ descriptionMax }} characters</p>
            <p class="sm-label" id="jf-create-places-title">Add it to</p>
            <p v-if="inventoryError" class="state-note err" role="alert">Couldn’t read available places: <span>{{ inventoryError }}</span> <button type="button" class="sm-btn" @click="refreshInventory({ fresh: true })">Try again</button></p>
            <div role="group" aria-labelledby="jf-create-places-title">
              <p class="sm-hint">Pick one or more. Each folder gets its own copy.</p>
              <label v-for="place in places" :key="place.id" class="jf-editor-place">
                <input type="checkbox" class="sm-check" v-model="selected" :value="place.id" :disabled="place.existing || !!place.outcome">
                <span><jf-agent :agent="{ ...place, path: homePath(place.path) }" :title="place.path"></jf-agent><small v-if="place.outcome?.error">{{ place.outcome.error }}</small>
                  <small v-else-if="place.outcome?.created">Created</small><small v-else-if="place.existing">Already here</small>
                  <small v-else-if="place.outcome?.occupied">Destination already exists</small></span>
              </label>
            </div>
            <p class="sm-label" id="jf-create-layouts-title">Start from</p>
            <p class="sm-hint">A starting layout. The preview shows it.</p>
            <div class="jf-create-cards" role="group" aria-labelledby="jf-create-layouts-title">
              <button v-for="layout in layouts" :key="layout.title" class="sm-btn" type="button" :aria-pressed="form.layout === layout.title" @click="chooseStarter(layout)">
                <svg class="jf-create-icon" viewBox="0 0 24 24" aria-hidden="true" v-html="layout.icon"></svg><strong>{{ layout.title }}</strong> <small>{{ layout.hint }}</small></button>
            </div>
            <label v-if="templates.length" class="jf-create-template">Stored template
              <select class="field" :value="form.template" @change="chooseStarter({ template: $event.target.value }); $event.target.value = form.template">
                <option value="">Choose a template</option><option v-for="name in templates" :key="name" :value="name">{{ name }}</option>
              </select>
            </label>
            <label class="sm-label" for="nf-body">Instructions</label>
            <div v-if="pendingStarter" class="jf-create-confirm" role="group" aria-label="Replace instructions?">
              <p>Replace your instructions with this starting text?</p>
              <button ref="keepInstructions" type="button" class="sm-btn sm-btn--accent" @click="keepInstructions">Keep editing</button>
              <button type="button" class="sm-btn" @click="applyStarter(pendingStarter)">Replace instructions</button>
            </div>
            <textarea class="sm-textarea sm-textarea--file" ref="body" id="nf-body" rows="8" v-model="form.body" :disabled="templateLoading"></textarea>
            <button type="button" class="sm-btn sm-btn--quiet" :disabled="loading || !!inventoryError"
              @click="$emit('ai', { name: form.name, description: form.description, body: form.body, scope: selected[0] })">{{ aiOn ? 'Create with AI or add metadata' : 'Add metadata' }}<svg class="jf-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg></button>
          </fieldset>
        </form>
        <aside class="jf-reader-details jf-reader-card jf-create-preview" aria-label="What will be created">
          <div><h2>What will be created</h2><p class="sm-hint">Nothing is written until you press Create.</p></div>
          <div v-if="name"><h3 class="sm-cap">In the Skills table</h3>
            <div class="jf-create-row">
              <p class="jf-create-row-name" translate="no">{{ name }}</p>
              <p class="jf-create-row-desc">{{ form.description.trim() || 'No description yet.' }}</p>
              <ul role="list"><li v-for="place in rowPlaces" :key="place.id" :title="place.name">
                <span class="jf-agent-mark sm-ag" :data-a="place.mark" aria-hidden="true">{{ place.initials }}</span><span class="sr-only">{{ place.name }}: </span><jf-status :status="place.state" :label="place.word"></jf-status>
              </li></ul>
            </div>
          </div>
          <div v-if="payload && targets.length"><h3 class="sm-cap">New files</h3><ul class="jf-create-files"><li v-for="place in targets" :key="place.id"><code translate="no" :title="place.path">{{ homePath(place.path) }}/{{ name }}/SKILL.md</code></li></ul></div>
          <div v-if="preview"><h3 class="sm-cap">SKILL.md will start like this</h3><pre class="sm-filetext" v-text="preview.content"></pre></div>
          <p v-else-if="previewError" class="state-note err" role="alert">{{ previewError }} <button type="button" class="sm-btn" @click="queuePreview">Retry preview</button></p>
          <p v-else class="sm-hint" role="status">{{ payloadKey ? 'Preparing file preview…' : 'Enter a valid name and description to see the file.' }}</p>
          <p v-for="place in removedPlaces" :key="JSON.stringify([place.id, place.path])" class="state-note" role="status">
            A removed place may still contain a partial copy: <code translate="no">{{ place.path || place.id }}</code>. Check its old folder before reusing it.
          </p>
          <p v-if="submitError || hasFailedPlaces" class="state-note err" role="alert">{{ submitError || 'Some places couldn’t be confirmed. Check those places before trying again.' }}
            <button v-if="hasFailedPlaces" ref="checkPlaces" type="button" class="sm-btn" :aria-disabled="checkingPlaces || loading ? 'true' : null"
              @click="checkFailedPlaces">{{ checkingPlaces ? 'Checking places…' : 'Check failed places' }}</button>
          </p>
          <p v-if="placeStatus || (hasOccupiedPlaces && !hasFailedPlaces)" ref="placeNotice" class="state-note" role="status" tabindex="-1">
            {{ placeStatus || 'The checked folders already contain an entry with this name.' }}
            <button v-if="hasOccupiedPlaces && !hasFailedPlaces" ref="recheckPlaces" type="button" class="sm-btn" :aria-disabled="checkingPlaces || loading ? 'true' : null"
              @click="checkFailedPlaces">{{ checkingPlaces ? 'Checking places…' : 'Recheck occupied places' }}</button>
          </p>
          <div class="jf-create-layouts jf-create-desktop-actions"><button type="button" class="sm-btn" :disabled="writing" @click="cancel">Cancel</button>
            <button class="sm-btn sm-btn--accent" type="submit" form="jf-create-form" :disabled="!ready">{{ submitLabel }}</button>
          </div>
        </aside>
      </div>
      <div class="jf-create-phone-actions" role="region" aria-label="Create skill">
        <button type="button" class="sm-btn" :disabled="writing" @click="cancel">Cancel</button>
        <button class="sm-btn sm-btn--accent" type="submit" form="jf-create-form" :disabled="!ready">{{ submitLabel }}</button>
      </div>
    </div>`,
    setup() { return { layouts, homePath }; },
  });
});
