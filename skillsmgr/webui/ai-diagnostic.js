/* Discovery, simulation, and selected local trace evidence for one skill. */
(function () {
  "use strict";
  const { api, enc } = window.SkillManagerDomain;
  const { confirmedRequest, savePromptSet } = window.JackfieldAi;
  const TRACE_LIMIT = 512 * 1024;
  const OPEN_CODE_EVENTS = new Set(["step_start", "step_finish", "text", "tool_use", "reasoning"]);

  function openCodeTrace(value) {
    const lines = value.trim().split(/\r?\n/).filter(line => line.trim());
    if (!value.trim() || lines.length > 2000) throw new Error("Use a complete OpenCode JSON run with up to 2,000 events.");
    const events = lines.map(line => JSON.parse(line));
    const sessions = new Set(events.map(event => event?.sessionID));
    const last = events.at(-1);
    if (sessions.size !== 1 || ![...sessions].every(id => typeof id === "string" && id) ||
        events[0]?.type !== "step_start" || events.some(event => !OPEN_CODE_EVENTS.has(event?.type)) ||
        last?.type !== "step_finish" || last.part?.reason !== "stop") {
      throw new Error("This trace does not show one completed OpenCode session.");
    }
    const skillEvents = events.filter(event => event.type === "tool_use" && event.part?.tool === "skill");
    if (skillEvents.some(event => event.part.state?.status !== "completed" ||
        !window.SkillsV2Model.validName(event.part.state?.input?.id))) {
      throw new Error("A skill event is incomplete or uses an unsupported format.");
    }
    return [...new Set(skillEvents.map(event => event.part.state.input.id))];
  }

  /* The discovery report is written for the command line: internal tier names, redacted paths and
   * flags. Say the same facts in plain words, from its structured fields. */
  const TIERS = [
    [/^(project|repo|workspace|nested)/, "the project’s copy"],
    [/^(personal|user|global|config)/, "your personal copy"],
    [/^(enterprise|admin)/, "the copy managed for this computer"],
    [/^(system|built-in|bundled)/, "its built-in copy"],
    [/^(plugins|extension)/, "a copy that an add-on provides"],
  ];
  const STOPPED_EARLY = /^(read truncated|the nested-root search stopped|a standalone)/;
  const NOT_CHECKED = {
    "project-outside-managed-roots": "That folder is outside the folders Sneck checks from this page, so nothing was checked. Leave the project path empty to check your personal folders.",
    "missing-project": "There is no folder at that project path, so nothing was checked.",
    "unknown-consumer": "Sneck has no documented rules for this agent, so it doesn’t guess which copy comes first.",
  };
  function discoveryLines(report, name) {
    if (NOT_CHECKED[report.resolution]) return [NOT_CHECKED[report.resolution]];
    const agent = report.label || "This agent";
    const entry = report.skills?.[name];
    const tiers = report.tiers || [];
    const skipped = tiers.some((tier) => (tier.skipped || []).some((copy) => copy.name === name));
    const answers = {
      resolved: () => `By ${agent}’s documented rules, it would use ${TIERS.find(([pattern]) => pattern.test(entry.winner_tier))?.[1] || "the copy in one of its skill folders"}.` +
        (entry.shadowed?.length ? " The other copies with this name come after it." : ""),
      ambiguous: () => `${agent} would find ${entry.candidates.length} copies named ${name} at the same level, and its rules don’t say which comes first.`,
      "no-merge": () => `${agent} keeps skills with the same name apart, so none replaces another.`,
      "undocumented-precedence": () => `${agent} doesn’t say which copy comes first when two share a name, so Sneck doesn’t pick one.`,
      "both-load-only": () => `${agent} loads a copy from a nested folder. Its rules don’t rank it against other copies.`,
    };
    const lines = [answers[entry?.resolution]?.() ||
      `${agent}’s documented folders hold no copy of ${name} it can load.` + (skipped ? " The copies found are switched off or can’t be read." : "")];
    if (report.unobservable_tiers?.length) lines.push(`${agent} also reads folders Sneck can’t see, so a copy there could change this.`);
    if ((report.warnings || []).some((warning) => STOPPED_EARLY.test(warning))) lines.push("Part of the check couldn’t be completed, so there may be copies it didn’t count.");
    return lines;
  }

  const AiDiagnostic = {
    props: { copy: Object, agentLabel: String, records: Array, editable: Boolean, aiAvailable: Boolean },
    emits: ["repair", "test-description"],
    mixins: [confirmedRequest("/api/ai/trigger-test")],
    data() { return { agents: [], consumer: this.copy.record.consumer || "", project: "", report: null,
      prompt: "", wanted: true, trace: null, traceError: "", traceSequence: 0, saved: "" }; },
    computed: {
      inputKey() { return JSON.stringify([this.prompt.trim(), this.wanted]); },
      canRequest() { return !!this.prompt.trim(); },
      entry() { return this.report?.skills?.[this.copy.name]; },
      discovery() { return this.report ? discoveryLines(this.report, this.copy.name) : []; },
      /* Paths outside Sneck's data folder arrive redacted: show the listed copy of the winning
       * scope when there is exactly one, and nothing otherwise. */
      winnerPath() {
        const winner = this.entry?.winner;
        if (!winner) return "";
        if (winner.path && !winner.path.startsWith("<redacted")) return window.SkillsV2Model.homePath(winner.path);
        const rows = winner.scope ? this.records.filter(row => row.name === this.copy.name && row.scope === winner.scope) : [];
        return rows.length === 1 ? window.SkillsV2Model.homePath(rows[0].physical_path || rows[0].path || "") : "";
      },
      /* ~/.codex/skills is not one of Codex's documented folders, so its rules never count a copy there. */
      codexAside() { return this.report?.consumer === "codex" && this.records.some(row => row.name === this.copy.name && row.scope === "codex"); },
      duplicates() { return this.records.filter(row => row.name === this.copy.name && row.scope === this.copy.scope).length; },
      choices() { return Object.entries(this.result?.prompts?.[0]?.choices || {}); },
    },
    watch: { result() { this.saved = ""; } },
    async mounted() {
      try {
        const response = await api("/api/workspaces");
        this.agents = response.adapters || [];
        if (!this.agents.some(agent => agent.id === this.consumer) && this.agents.some(agent => agent.id === this.copy.scope)) this.consumer = this.copy.scope;
      } catch (error) { this.error = error.message; }
    },
    methods: {
      async inspect() {
        if (this.busy || !this.consumer) return;
        this.busy = true; this.error = ""; this.report = null;
        try {
          const url = `/api/doctor?explain=${enc(this.consumer)}&skill=${enc(this.copy.name)}${this.project.trim() ? "&project=" + enc(this.project.trim()) : ""}`;
          this.report = (await api(url)).explain;
        } catch (error) { this.error = error.message; }
        finally { this.busy = false; }
      },
      promptRows() { return [{ text: this.prompt.trim(), expected: this.wanted ? this.copy.name : null }]; },
      requestBody(estimate) { return { scope: this.copy.scope, prompts: this.promptRows(), repeats: 3, estimate }; },
      async saveCase() {
        if (this.busy || !this.result || this.key !== this.inputKey) return;
        this.busy = true; this.error = "";
        try {
          await savePromptSet(this.copy.scope, this.promptRows());
          this.saved = "Saved to this scope’s regression prompts.";
        } catch (error) { this.error = error.message; }
        finally { this.busy = false; }
      },
      async readTrace(event) {
        const sequence = ++this.traceSequence;
        const file = event.target.files?.[0];
        this.trace = null; this.traceError = "";
        if (!file) return;
        try {
          if (file.size > TRACE_LIMIT) throw new Error("Choose a trace at most 512 KB.");
          const names = openCodeTrace(await file.text());
          if (sequence === this.traceSequence) this.trace = names;
        } catch (error) {
          if (sequence === this.traceSequence) this.traceError = error instanceof SyntaxError ? "The trace is not valid JSONL." : error.message;
        }
      },
    },
    template: `<div class="ai-diagnosis">
      <p><strong class="tp-mono" translate="no">{{ copy.name }}</strong> in {{ agentLabel }}</p>
      <details v-if="copy.path" class="paths">
        <summary>Skill folder</summary>
        <code translate="no">{{ copy.path }}</code>
      </details>
      <p class="tp-fine" v-if="copy.record.disabled">This copy is disabled on disk.</p>
      <p class="tp-fine" v-if="copy.record.frontmatter_extensions?.['disable-model-invocation'] === true">Its frontmatter declares manual invocation.</p>
      <p class="tp-fine" v-if="duplicates > 1">{{ duplicates }} copies share this name in the selected scope. Simulation resolves names.</p>
      <section aria-labelledby="diag-discovery">
        <h3 id="diag-discovery">Discovery on disk</h3>
        <div class="diag-pair">
          <label class="tp-field">Agent<select class="field" v-model="consumer" :disabled="busy" @change="report=null"><option value="">Choose an agent</option><option v-for="agent in agents" :key="agent.id" :value="agent.id">{{ agent.label }}</option></select></label>
          <label class="tp-field">Project path (optional)<input class="field" maxlength="4096" v-model="project" :disabled="busy" @input="report=null"></label>
        </div>
        <button type="button" class="btn btn-line btn-sm" :disabled="busy || !consumer" @click="inspect()">Check discovery</button>
        <div v-if="report" class="ai-confirm" role="status">
          <p v-for="(line, i) in discovery" :key="i" :class="i ? 'tp-fine' : null">{{ line }}</p>
          <p v-if="winnerPath">Suggested copy <code translate="no">{{ winnerPath }}</code></p>
          <p v-if="codexAside" class="tp-fine">Codex doesn’t list ~/.codex/skills as one of its skill folders, so a copy there isn’t counted.</p>
          <p class="tp-fine">No AI was used.</p>
        </div>
      </section>
      <section v-if="copy.description" aria-labelledby="diag-description">
        <h3 id="diag-description">Its description</h3>
        <p class="tp-fine">An agent picks a skill by reading this line and nothing else.</p>
        <p class="diag-desc" translate="no">{{ copy.description }}</p>
        <div class="tp-acts" v-if="aiAvailable"><button type="button" id="diag-test-description" class="btn btn-line btn-sm" aria-controls="dialog-drawer" @click="$emit('test-description')">Test this description</button>
          <span class="tp-fine">Opens beside this dialog. Shows what will be sent first.</span></div>
      </section>
      <section aria-labelledby="diag-simulation">
        <h3 id="diag-simulation">Simulate a request</h3>
        <label class="tp-field">Request<textarea class="field ai-edit-field" rows="2" maxlength="600" :disabled="busy" v-model="prompt"></textarea></label>
        <label class="tp-check"><input type="checkbox" :disabled="busy" v-model="wanted"> This request should select {{ copy.name }}</label>
        <div class="tp-acts">
          <button type="button" class="btn btn-line btn-sm" :disabled="busy || !prompt.trim()" @click="request(true)">Preview simulation</button>
          <button type="button" class="btn btn-line btn-sm" v-if="editable" :disabled="!prompt.trim() || busy" @click="$emit('repair', prompt.trim())">Edit skill using this request</button>
        </div>
        <ai-confirm v-if="estimate && key === inputKey && !result" :estimate="estimate" :busy="busy" label="" small no-cancel send="Send and simulate" @send="request(false)"></ai-confirm>
        <div v-if="result && key === inputKey" class="ai-confirm">
          <p>Simulated {{ result.repeats }} times with {{ result.run.model }}. This scope supplied {{ result.listed }} skill description{{ result.listed === 1 ? '' : 's' }}.</p>
          <ul v-if="choices.length"><li v-for="[name, count] in choices" :key="name">{{ name === '(none)' ? 'No skill' : name }} · {{ count }}</li></ul>
          <p v-else>There were no conclusive choices.</p>
          <p v-if="result.invalid_answers || result.missing_answers">Incomplete or invalid answers were reported.</p>
          <button type="button" class="btn btn-line btn-sm" :disabled="busy || !!saved" @click="saveCase()">Save regression case</button>
          <p v-if="saved" role="status">{{ saved }}</p>
        </div>
      </section>
      <p v-if="busy" role="status">Checking…</p><p v-if="error" class="state-note err" role="alert">{{ error }}</p>
      <details class="tp-more">
        <summary>Observed invocation from an OpenCode trace</summary>
        <p class="tp-fine">Select OpenCode 2.3.2 JSONL from one completed run. The file is read in this browser.</p>
        <input aria-label="OpenCode JSONL trace" type="file" accept=".jsonl,.json,.txt" @change="readTrace($event)">
        <p v-if="traceError" class="state-note err" role="alert">{{ traceError }} Invocation is unknown.</p>
        <p v-else-if="trace" role="status">{{ trace.includes(copy.name) ? 'A completed skill load named ' + copy.name + ' was recorded.' : 'No completed load of ' + copy.name + ' was recorded.' }} This trace identifies skills by name.</p>
      </details>
    </div>`,
  };
  window.Jackfield.register((app) => {
    app.component("ai-diagnostic", AiDiagnostic);
  });
})();
