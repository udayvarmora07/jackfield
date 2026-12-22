/* Move rules into skills: look at the sections of your CLAUDE.md and AGENTS.md files, see which could
 * be skills, and draft one into the New skill form. Loaded lazily like the other tool pages.
 * Every answer comes from the server; this screen reads, shows and hands one drafted section on.
 * It never edits an instruction file and never puts a section's text in the address. */
"use strict";

window.Jackfield.register((app) => {
  const Domain = window.SkillManagerDomain;
  const Model = window.SkillsV2Model;
  const FILTERS = [
    ["all", "All sections"], ["skill", "Could be a skill"], ["decide", "You decide"], ["keep", "Keep as a rule"],
  ];
  const BASE = "/api/rules-to-skills";
  /* The last section drafted from this page. It lives only in memory, so a reload forgets it. */
  let lastDraft = null;

  function plural(count, one, many) {
    return count === 1 ? one : (many || one + "s");
  }

  app.component("jf-rules-to-skills-screen", {
    props: {
      groupsOn: { type: Object, default: () => ({}) },
      trackingReady: { type: Boolean, default: true },
      trackingError: { type: String, default: "" },
      locale: { type: String, default: "en" },
    },
    emits: ["tool-group", "retry-tracking", "draft-skill"],
    data() {
      return {
        alive: true, loading: true, loadError: "", result: null,
        projects: [], projectsLoaded: false, projectsError: "", scope: lastDraft ? lastDraft.scope : "",
        filter: "all", drafting: "", sectionError: null, live: "",
        after: lastDraft, copied: false, copyFailed: false, listGen: 0, projectGen: 0,
      };
    },
    computed: {
      offGroup() {
        if (Model.toolAvailable(this.groupsOn || {}, "rules-to-skills")) return null;
        const group = Model.toolGroups.find((item) => item.items.some((tool) => tool.id === "rules-to-skills"));
        if (!group) return null;
        const named = Model.advancedDirectory.find((item) => item.key === group.key);
        return {
          key: group.key, name: (named && named.label) || group.label || "",
          others: group.items.filter((item) => item.id !== "rules-to-skills").map((item) => item.name),
        };
      },
      filterList() { return FILTERS; },
      files() { return this.result && Array.isArray(this.result.files) ? this.result.files : []; },
      usableProjects() { return this.projects.filter((row) => row.status === "ok"); },
      counts() {
        const found = { all: 0, skill: 0, decide: 0, keep: 0 };
        for (const file of this.files) {
          for (const row of file.sections || []) { found[row.answer] += 1; found.all += 1; }
        }
        return found;
      },
      /* The one number people come for: how much could stop being sent with every request. */
      movable() {
        if (!this.hasSections) return "";
        const rows = this.files.flatMap((file) => file.sections || []).filter((row) => row.answer === "skill");
        if (!rows.length) return "Nothing here clearly belongs in a skill.";
        const total = this.files.reduce((sum, file) => sum + (Number(file.tokens) || 0), 0);
        const moved = rows.reduce((sum, row) => sum + (Number(row.tokens) || 0), 0);
        return this.fmt(rows.length) + " " + plural(rows.length, "section") + " could be a skill: about "
          + this.fmt(moved) + " of " + this.fmt(total) + " tokens.";
      },
      hasSections() { return this.counts.all > 0; },
      scopeLabel() {
        if (!this.scope) return "your own rules";
        const row = this.projects.find((item) => item.path === this.scope);
        return row ? row.name : this.scope;
      },
    },
    watch: {
      trackingReady(ready) {
        if (ready && this.alive) this.loadProjects();
      },
    },
    mounted() {
      this.loadList();
      if (this.trackingReady) this.loadProjects();
    },
    beforeUnmount() {
      this.alive = false;
      this.listGen++; this.projectGen++;
      this.drafting = ""; this.live = "";
    },
    methods: {
      fmt(value) { return Domain.formatNumber(Number(value) || 0, this.locale); },
      friendly(message) {
        const text = String(message || "Something went wrong.");
        return text.replace(/(?:\/[^\s'":]+)+\/([^\s'":/]+)/g, "$1")
          .replace(/traceback|(?:UnicodeDecode|Recursion|Permission|FileNotFound|Operational)Error|\[Errno \d+\]/gi,
            "The operation could not be completed. Try again.");
      },
      listUrl() { return BASE + (this.scope ? "?project=" + encodeURIComponent(this.scope) : ""); },
      async loadProjects() {
        if (this.projectsLoaded && !this.projectsError) return;
        const gen = ++this.projectGen;
        this.projectsError = "";
        try {
          const payload = await Domain.api("/api/project-skills");
          if (!this.alive || gen !== this.projectGen) return;
          this.projects = Array.isArray(payload && payload.projects) ? payload.projects : [];
          this.projectsLoaded = true;
          if (this.scope && !this.usableProjects.some((row) => row.path === this.scope)) {
            this.scope = ""; this.loadList(); // the drafted project left the list since
          }
        } catch (error) {
          if (!this.alive || gen !== this.projectGen) return;
          this.projectsLoaded = true;
          this.projectsError = this.friendly(error && error.message || "Sneck could not read your project folders.");
        }
      },
      async loadList() {
        const gen = ++this.listGen;
        this.loading = true; this.loadError = ""; this.sectionError = null;
        try {
          const payload = await Domain.api(this.listUrl(), { fresh: true });
          if (!this.alive || gen !== this.listGen) return;
          this.result = payload;
          this.live = this.summary();
        } catch (error) {
          if (!this.alive || gen !== this.listGen) return;
          this.result = null;
          this.loadError = this.friendly(error && error.message || "Sneck could not read the instruction files.");
          this.live = this.loadError;
        } finally {
          if (this.alive && gen === this.listGen) this.loading = false;
        }
      },
      summary() {
        const files = this.files.length, sections = this.counts.all;
        return "Found " + this.fmt(files) + " " + plural(files, "file") + " and " + this.fmt(sections) + " "
          + plural(sections, "section") + " for " + this.scopeLabel + "." + (this.movable ? " " + this.movable : "");
      },
      onScope(event) {
        this.scope = event.target.value;
        this.result = null; this.filter = "all";
        this.loadList();
      },
      onFilter(event) { this.filter = event.target.value; },
      filterLabel(entry) { return entry[1] + " (" + this.fmt(this.counts[entry[0]]) + ")"; },
      visible(file) {
        const rows = file.sections || [];
        return this.filter === "all" ? rows : rows.filter((row) => row.answer === this.filter);
      },
      title(row) {
        const name = row.heading || (row.front_matter ? "Front matter and opening text" : "Opening text");
        return row.duplicate ? name + " (same name as an earlier section)" : name;
      },
      levelClass(row) { return "rs-l" + Math.min(Math.max(row.level || 1, 1), 4); },
      lineRange(row) { return row.start === row.end ? "Line " + this.fmt(row.start) : "Lines " + this.fmt(row.start) + "-" + this.fmt(row.end); },
      sectionMeta(row) { return this.lineRange(row) + " · about " + this.fmt(row.tokens) + " tokens"; },
      fileMeta(file) {
        return this.fmt(file.lines) + " " + plural(file.lines, "line") + " · about " + this.fmt(file.tokens) + " tokens (an estimate)";
      },
      sizeNote(file) {
        return file.bytes ? "It is " + this.fmt(Math.round(file.bytes / 1024)) + " KiB." : "";
      },
      keyOf(file, row) { return file.label + "#" + row.index; },
      errorFor(file, row) { return this.sectionError && this.sectionError.key === this.keyOf(file, row) ? this.sectionError : null; },
      async draft(file, row) {
        if (this.drafting || !file.hash) return;
        const key = this.keyOf(file, row);
        this.drafting = key; this.sectionError = null;
        const gen = this.listGen;
        const url = BASE + "?" + (this.scope ? "project=" + encodeURIComponent(this.scope) + "&" : "")
          + "file=" + encodeURIComponent(file.label) + "&section=" + encodeURIComponent(String(row.index))
          + "&hash=" + encodeURIComponent(file.hash);
        try {
          const payload = await Domain.api(url, { fresh: true });
          if (!this.alive) return;
          const draft = payload && payload.draft;
          if (!draft || typeof draft.name !== "string" || typeof draft.body !== "string") {
            throw new Error("Sneck could not draft this section.");
          }
          const after = payload.after || {};
          lastDraft = { scope: this.scope, title: this.title(row), file: file.label, sentence: after.sentence || "", pointer: after.pointer || "" };
          this.$emit("draft-skill", { name: draft.name, description: draft.description || "", body: draft.body });
        } catch (error) {
          if (!this.alive || gen !== this.listGen) return;
          this.sectionError = { key, code: error && error.code || "",
            message: this.friendly(error && error.message || "Sneck could not draft this section.") };
          this.live = this.sectionError.message;
        } finally {
          if (this.alive) this.drafting = "";
        }
      },
      dismissAfter() { lastDraft = null; this.after = null; this.copied = false; this.copyFailed = false; },
      async copyPointer() {
        const text = this.after ? this.after.pointer : "";
        try {
          if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error("Clipboard unavailable.");
          await navigator.clipboard.writeText(text);
          this.copied = true; this.copyFailed = false;
          this.live = "Copied to the clipboard.";
        } catch (_) {
          this.copied = false; this.copyFailed = true;
          this.live = "Could not copy. Select the line and copy it.";
        }
      },
    },
    template: `
    <section class="page jf-rules-to-skills" :aria-busy="loading || drafting ? 'true' : null">
      <div class="ps-wrap rs-wrap">
        <h1 id="h1" ref="heading" tabindex="-1" class="h1">Move rules into skills</h1>
        <p class="lede">Instruction files such as CLAUDE.md and AGENTS.md are sent with every request. Some parts are steps you need only sometimes. A skill is read only when it fits the task, so those parts can live there instead.</p>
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
          <p class="ps-hint">This tool belongs to {{ offGroup.name }}, which is switched off in What to track. Turning it on brings back the other tools in the group and their settings, which are kept.</p>
          <div class="ps-actions">
            <button type="button" class="sm-btn sm-btn--accent" @click="$emit('tool-group', offGroup.key, true)">Turn it on</button>
            <a class="sm-btn" href="#/settings/tracking">Open What to track</a>
          </div>
        </template>
        <template v-else>
          <ol class="rs-steps">
            <li>Choose your own rules or one project.</li>
            <li>Read the answer for each section. Sneck only suggests.</li>
            <li>Draft a skill from a section. You finish and save it on the New skill page.</li>
            <li>When the skill works, delete those lines from the file yourself. Sneck never edits these files.</li>
          </ol>
          <p class="ps-notice rs-warn" role="note"><ic name="info" cls="i-s"></ic> Moving a rule that should apply every time weakens it, because a skill is read only when it fits. When you are not sure, keep it as a rule.</p>

          <div v-if="after" class="rs-after" role="region" aria-label="After you save the skill">
            <h2 class="ps-h2 rs-after-title">After you save the skill</h2>
            <p>You drafted a skill from “{{ after.title }}”. {{ after.sentence }} Open the file and check those lines first.</p>
            <p class="rs-after-pointer"><span class="rs-pointer">{{ after.pointer }}</span></p>
            <div class="ps-actions rs-after-actions">
              <button type="button" class="sm-btn" @click="copyPointer">{{ copied ? 'Copied' : 'Copy this line' }}</button>
              <button type="button" class="sm-btn" @click="dismissAfter">Dismiss</button>
            </div>
            <p class="ps-hint">Put that line where the old lines were. If you gave the skill another name, change the name in the line.</p>
            <p v-if="copyFailed" class="ps-hint" role="status">Could not copy. Select the line and copy it.</p>
          </div>

          <div class="rs-choose">
            <div class="rs-field">
              <label class="ps-label" for="rs-scope">Look at</label>
              <select id="rs-scope" class="field ps-project-select" :value="scope" :disabled="loading" @change="onScope($event)">
                <option value="">My own rules</option>
                <option v-for="row in projects" :key="row.path" :value="row.path" :disabled="row.status !== 'ok'">{{ row.name }} · {{ row.path }}{{ row.status !== 'ok' && row.reason ? ' (' + row.reason + ')' : '' }}</option>
              </select>
            </div>
            <div v-if="hasSections" class="rs-field">
              <label class="ps-label" for="rs-filter">Show</label>
              <select id="rs-filter" class="field ps-project-select" :value="filter" @change="onFilter($event)">
                <option v-for="entry in filterList" :key="entry[0]" :value="entry[0]">{{ filterLabel(entry) }}</option>
              </select>
            </div>
          </div>
          <p v-if="projectsError" class="ps-hint rs-fine" role="status">{{ projectsError }} <button type="button" class="sm-btn" @click="loadProjects">Try again</button></p>
          <p v-else-if="projectsLoaded && !usableProjects.length" class="ps-hint rs-fine">To look at a project, <a href="#/settings/tracking/add-project">add its folder</a> first.</p>

          <template v-if="loading">
            <div class="ps-skeleton" aria-busy="true">
              <p class="sr-only" role="status">Reading the instruction files…</p>
              <div class="skeleton ps-sk-line"></div>
              <div class="skeleton ps-sk-block"></div>
            </div>
          </template>
          <template v-else-if="loadError">
            <div class="state-note err rs-error" role="alert">
              {{ loadError }}
              <button type="button" class="sm-btn" @click="loadList">Try again</button>
            </div>
          </template>
          <template v-else-if="!files.length">
            <div class="ps-empty">
              <h2 class="ps-h2">No instruction files found</h2>
              <p class="ps-hint">Sneck looked for CLAUDE.md, AGENTS.md and GEMINI.md for {{ scopeLabel }} and found none.</p>
            </div>
          </template>
          <template v-else>
            <p v-if="movable" class="rs-movable">{{ movable }}</p>
            <section v-for="(file, fileIndex) in files" :key="file.label" class="rs-file" :aria-labelledby="'rs-file-' + fileIndex">
              <h2 :id="'rs-file-' + fileIndex" class="ps-h2 rs-file-title">{{ file.label }}</h2>
              <p v-if="file.state === 'ok'" class="rs-file-meta">{{ fileMeta(file) }}</p>
              <p v-if="file.imports" class="ps-hint rs-fine">{{ fmt(file.imports) }} {{ file.imports === 1 ? 'line pulls' : 'lines pull' }} in other files with @. Sneck does not read those files.</p>
              <p v-if="file.state !== 'ok'" class="ps-notice ps-notice--warn rs-state" role="status">{{ file.message }} {{ sizeNote(file) }}</p>
              <ul v-if="file.sections && file.sections.length" class="rs-sections">
                <li v-for="row in visible(file)" :key="row.index" class="rs-section" :class="levelClass(row)">
                  <div class="rs-head">
                    <span class="rs-answer" :class="'rs-answer--' + row.answer">{{ row.answer_label }}</span>
                    <h3 class="rs-title">{{ title(row) }}</h3>
                  </div>
                  <p class="rs-meta">{{ sectionMeta(row) }}</p>
                  <p class="rs-reason">{{ row.reason }}</p>
                  <details v-if="row.evidence && row.evidence.length" class="ps-more rs-evidence">
                    <summary>Lines behind this answer</summary>
                    <ul class="rs-evidence-list">
                      <li v-for="item in row.evidence" :key="item.line"><span class="rs-line">Line {{ fmt(item.line) }}</span> <code class="rs-quote">{{ item.text }}</code></li>
                    </ul>
                    <button v-if="row.answer === 'keep'" type="button" class="sm-btn rs-anyway" :disabled="!!drafting" :aria-label="'Draft a skill anyway from ' + title(row)" @click="draft(file, row)">{{ drafting === keyOf(file, row) ? 'Drafting…' : 'Draft a skill anyway' }}</button>
                  </details>
                  <div v-if="row.answer !== 'keep'" class="ps-actions rs-actions">
                    <button type="button" class="sm-btn" :class="{ 'sm-btn--accent': row.answer === 'skill' }" :disabled="!!drafting" :aria-label="'Draft a skill from ' + title(row)" @click="draft(file, row)">{{ drafting === keyOf(file, row) ? 'Drafting…' : 'Draft a skill' }}</button>
                  </div>
                  <div v-if="errorFor(file, row)" class="state-note err rs-error" role="alert">
                    {{ errorFor(file, row).message }}
                    <button v-if="errorFor(file, row).code === 'file_changed'" type="button" class="sm-btn" @click="loadList">Reload the list</button>
                  </div>
                </li>
              </ul>
              <p v-if="file.sections && file.sections.length && !visible(file).length" class="ps-hint">No sections in this file match that filter.</p>
            </section>
          </template>
        </template>
      </div>
    </section>`,
  });
});
