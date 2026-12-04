/* The AI helpers inside the review, recovery and compare screens: explain a
 * copy difference, compare outputs, explain an install or update review. They
 * change with those screens, not with the AI tool pages. */
(function () {
  const { api, enc, post } = window.SkillManagerDomain;
  const { confirmedRequest } = window.JackfieldAi;

  const AiCopyBrief = {
    props: { rows: Array, fromLabel: String, toLabel: String },
    mixins: [confirmedRequest("/api/ai/copy-diff")],
    computed: {
      excerpts() {
        const text = side => this.rows.map(row => row[side]?.text || "").join("\n").slice(0, 12000);
        return { before: text("before"), after: text("after") };
      },
      inputKey() { return JSON.stringify(this.excerpts); },
    },
    methods: {
      requestBody(estimate) { return { ...this.excerpts, estimate, plan: estimate ? undefined : this.estimate?.plan }; },
    },
    template: `<details class="tp-more">
      <summary>Explain changes with AI</summary>
      <p class="tp-fine">Uses excerpts from the comparison above, up to 12,000 characters per copy.</p>
      <button type="button" class="btn btn-line btn-sm" :disabled="busy" @click="request(true)">Preview AI request</button>
      <p v-if="busy" role="status">Preparing explanation…</p><p v-if="error" class="state-note err" role="alert">{{ error }}</p>
      <div v-if="estimate && key === inputKey && !result" class="ai-confirm">
        <p v-for="(line,i) in egressLines(estimate.egress)" :key="i">{{ line }}</p><p>{{ estimate.run.model }} at <code>{{ estimate.destination }}</code>.</p>
        <button type="button" class="btn btn-ink btn-sm" :disabled="busy" @click="request(false)">Explain changes</button>
      </div>
      <div v-if="result && key === inputKey" class="ai-confirm">
        <p v-if="!result.changes.length">The model returned no changes with a matching quote.</p>
        <p v-for="(change, i) in result.changes" :key="i">{{ change.text }} <b>{{ change.file === 'before' ? fromLabel : toLabel }}</b> <q>{{ change.quote }}</q></p>
        <p class="tp-fine">Review the underlying differences before syncing. {{ result.run.model }}</p>
      </div>
    </details>`,
  };

  /* Paired trial statistics (skillsmgr/trial_stats.py). "Inconclusive" is a
   * real answer: the interval includes zero or there were too few trials. */
  const TrialStats = {
    props: { stats: Object, title: String, labels: Object, numbered: Boolean },
    computed: {
      verdict() { return { helps: ["ok", "Helps"], hurts: ["bad", "Worse"], inconclusive: ["warn", "Inconclusive"],
        ungraded: ["off", "Not graded"] }[this.stats.verdict] || ["off", this.stats.verdict]; },
    },
    methods: {
      signed(n) { const v = Math.round(n * 100); return (v > 0 ? "+" : "") + v + " pts"; },
      name(key) { return (this.labels && this.labels[key]) || key; },
      caseName(c) { return this.numbered ? "Request " + (c + 1) : "Case " + c; },
      tokens(key) { const v = this.stats.tokens.mean_output_tokens[key]; return v === null ? "unknown" : Math.round(v); },
    },
    template: `<div class="ai-confirm" role="group" :aria-label="title">
      <p><span :class="['pill', verdict[0]]">{{ verdict[1] }}</span> {{ title }}</p>
      <p v-if="stats.lift !== null" class="tp-fine">{{ name(stats.treatment) }} passed {{ Math.round(stats.pass_rate[stats.treatment] * 100) }}% and {{ name(stats.baseline) }} {{ Math.round(stats.pass_rate[stats.baseline] * 100) }}% of graded outputs. Difference {{ signed(stats.lift) }}, {{ Math.round(stats.confidence * 100) }}% interval {{ signed(stats.interval[0]) }} to {{ signed(stats.interval[1]) }}, over {{ stats.paired_cases }} {{ stats.paired_cases === 1 ? 'case' : 'cases' }} × {{ stats.trials }} {{ stats.trials === 1 ? 'trial' : 'trials' }}: {{ stats.reason }}.</p>
      <p v-else class="tp-fine">{{ stats.reason }}.</p>
      <p v-if="stats.min_detectable != null" class="tp-fine">With {{ stats.paired_cases }} {{ stats.paired_cases === 1 ? 'case' : 'cases' }}, only a true difference of about {{ Math.round(stats.min_detectable * 100) }} points or more would reliably show. More cases narrow this; more repeats help less.</p>
      <p v-if="stats.excluded" class="tp-fine">{{ stats.excluded }} incomplete or ungraded {{ stats.excluded === 1 ? 'output was' : 'outputs were' }} left out.</p>
      <p v-if="stats.tokens.regression" class="tp-issue warn">{{ name(stats.treatment) }} uses more output tokens: about {{ tokens(stats.treatment) }} against {{ tokens(stats.baseline) }} per answer.</p>
      <p v-for="f in stats.non_discriminating" :key="f.case + '-' + f.assertion" class="tp-issue warn">{{ caseName(f.case) }}, check {{ f.assertion + 1 }} always {{ f.always === 'passes' ? 'passes' : 'fails' }}, so it cannot tell the versions apart.</p>
    </div>`,
  };

  const AiCompare = {
    props: { reviewId: String, example: String },
    mixins: [confirmedRequest("/api/ai/compare-edit")],
    data() { return { cases: [{ prompt: this.example || "", contains: "", not_contains: "" }], without: false, comparisonModel: "", trials: 3 }; },
    computed: {
      inputKey() { return JSON.stringify([this.reviewId, this.cases, this.without, this.comparisonModel.trim(), this.trials]); },
      canRequest() { return this.cases.every(row => row.prompt.trim()); },
      modelResults() { const r = this.result; return r ? [{ model: r.run.model, cases: r.cases, statistics: r.statistics },
        ...(r.comparison_model && r.alternate_cases.length ? [{ model: r.comparison_model, cases: r.alternate_cases, statistics: r.alternate_statistics }] : [])] : []; },
    },
    methods: {
      addCase() { if (this.cases.length < 6) this.cases.push({ prompt: "", contains: "", not_contains: "" }); },
      requestBody(estimate) {
        return { review_id: this.reviewId, cases: this.cases, without_skill: this.without, comparison_model: this.comparisonModel.trim(),
          trials: this.trials, estimate, plan: estimate ? undefined : this.estimate?.plan };
      },
      label(key) { return {current: "Current", candidate: "Proposed", without_skill: "Without skill"}[key] || key; },
      outcome(variant) {
        if (variant.trials.length > 1) {
          const graded = variant.trials.filter(t => t.passed !== null);
          return graded.length ? graded.filter(t => t.passed).length + "/" + graded.length + " trials passed" : "Review outputs";
        }
        return !variant.complete ? "Incomplete" : variant.grade.graded ? variant.grade.passed + "/" + variant.grade.total + " checks passed" : "Review output";
      },
      statRows(stats) { return Object.entries(stats || {}).map(([key, value]) => ({ key, value,
        title: key === "candidate_vs_current" ? "Proposed compared with current" : "Proposed compared with no skill" })); },
      async downloadEvidence() {
        const id = this.result?.run_id;
        if (!id || this.busy) return;
        this.busy = true; this.error = "";
        try {
          const evidence = await api(`/api/ai/runs/${enc(id)}`);
          const url = URL.createObjectURL(new Blob([JSON.stringify(evidence, null, 2) + "\n"], {type: "application/json"}));
          const link = document.createElement("a");
          link.href = url; link.download = id + ".json"; link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch (error) { this.error = error.message; }
        finally { this.busy = false; }
      },
    },
    template: `<details class="tp-more">
      <summary>Compare outputs with AI</summary>
      <p class="tp-fine">Compare the same requests with each version supplied as instructions. Use the trigger test to check skill selection.</p>
      <fieldset class="instance-metadata" v-for="(row, i) in cases" :key="i" :disabled="busy">
        <legend>Test request {{ i + 1 }}</legend>
        <label class="tp-field">Request<textarea class="field instance-create-body" rows="2" maxlength="4000" v-model="row.prompt"></textarea></label>
        <label class="tp-field">Output should contain (optional)<input class="field" maxlength="500" v-model="row.contains"></label>
        <label class="tp-field">Output should exclude (optional)<input class="field" maxlength="500" v-model="row.not_contains"></label>
        <button type="button" class="btn btn-soft btn-sm" v-if="cases.length > 1" @click="cases.splice(i, 1)">Remove request {{ i + 1 }}</button>
      </fieldset>
      <label class="tp-check"><input type="checkbox" :disabled="busy" v-model="without"> Include an output without skill instructions</label>
      <label class="tp-field">Second model ID on the same provider (optional)<input class="field" maxlength="160" :disabled="busy" v-model="comparisonModel"></label>
      <label class="tp-field">Repeat each request<select class="field" :disabled="busy" v-model.number="trials"><option :value="1">Once</option><option :value="3">3 times</option><option :value="5">5 times</option></select></label>
      <p class="tp-fine">Model answers vary between runs. Repeats show whether a difference holds up; one run is reported as inconclusive.</p>
      <div class="tp-acts">
        <button type="button" class="btn btn-line btn-sm" :disabled="busy || cases.length >= 6" @click="addCase()">Add request</button>
        <button type="button" class="btn btn-line btn-sm" :disabled="busy || !canRequest" @click="request(true)">Preview comparison</button>
      </div>
      <p v-if="busy" role="status">Preparing comparison…</p>
      <p v-if="error" class="state-note err" role="alert">{{ error }}</p>
      <div v-if="estimate && key === inputKey && !result" class="ai-confirm">
        <p v-for="(line,i) in egressLines(estimate.egress)" :key="i">{{ line }}</p><p>{{ estimate.calls_planned }} calls to {{ estimate.run.model }}<template v-if="estimate.comparison_model"> and {{ estimate.comparison_model }}</template> at <code>{{ estimate.destination }}</code>.</p>
        <button type="button" class="btn btn-ink btn-sm" :disabled="busy" @click="request(false)">Run comparison</button>
      </div>
      <template v-if="result && key === inputKey">
        <p class="tp-fine">{{ result.run.model }} · evidence {{ result.run_id }}</p>
        <p v-if="result.alternate_error" class="tp-fine" role="status">{{ result.comparison_model }} did not finish: {{ result.alternate_error }} Results from {{ result.run.model }} are kept.</p>
        <button type="button" class="btn btn-line btn-sm" :disabled="busy" @click="downloadEvidence()">Download test evidence</button>
        <section v-for="group in modelResults" :key="group.model" class="ai-confirm">
          <h4>{{ group.model }}</h4>
          <trial-stats v-for="row in statRows(group.statistics)" :key="row.key" :stats="row.value" :title="row.title" numbered
            :labels="{ current: 'Current', candidate: 'Proposed', without_skill: 'Without skill' }"></trial-stats>
          <div v-for="(pair, i) in group.cases" :key="i"><p>Request {{ i + 1 }}</p>
            <details v-for="(variant, name) in pair" :key="name"><summary>{{ label(name) }} · {{ outcome(variant) }}</summary><pre class="ai-run-text">{{ variant.output }}</pre><p v-if="variant.trials.length > 1" class="tp-fine">Showing trial 1 of {{ variant.trials.length }}.</p></details>
          </div>
        </section>
      </template>
    </details>`,
  };

  const AiBriefing = {
    props: { kind: String, reviewId: String },
    data() { return { configured: null, busy: false, error: "", estimate: null, brief: null }; },
    watch: { reviewId() { this.estimate = null; this.brief = null; this.error = ""; } },
    async mounted() { try { this.configured = !!(await api("/api/ai/settings")).configured; } catch (e) { this.configured = false; } },
    methods: {
      fmt(n) { return window.SkillManagerDomain.formatNumber(Number(n), window.JackfieldPrefs.get("locale")); },
      body(estimate) { return { kind: this.kind, review_id: this.reviewId, estimate }; },
      async run(estimate) {
        this.busy = true; this.error = "";
        try { const r = await post("/api/ai/review-briefing", this.body(estimate)); if (estimate) { this.estimate = r; this.brief = null; } else { this.brief = r; this.estimate = null; } }
        catch (e) { this.error = (e && e.message) || String(e); } finally { this.busy = false; }
      },
      matchLabel(m) { return { yes: "Description matches what it does", partly: "Description is partly accurate", no: "Description does not match what it does", unclear: "Could not tell" }[m] || m; },
      matchTone(m) { return { yes: "ok", partly: "warn", no: "bad" }[m] || "off"; },
      opinionLabel(o) { return { "likely-real": "Model thinks this is real", "likely-false-positive": "Model thinks this is a false alarm", unclear: "Model is unsure" }[o] || o; },
    },
    template: `
    <section v-if="reviewId" class="ai-brief" aria-label="AI briefing">
      <div class="tp-panel-h"><h3>Explain with AI <small class="tp-count">your own key · advisory</small></h3>
        <a v-if="configured===false" class="btn btn-line btn-sm" href="#/advanced/ai-settings">Set up AI</a>
        <button v-else-if="!estimate && !brief" class="btn btn-line btn-sm" :disabled="busy || configured===null" @click="run(true)">Explain this change</button></div>
      <p v-if="error" class="v2-tool-error" role="alert">{{ error }}</p>
      <p v-if="busy" class="v2-tool-status" role="status"><span class="v2-dot" aria-hidden="true"></span>Working…</p>
      <ai-confirm v-if="estimate" :estimate="estimate" :busy="busy" label="" small send="Send and explain" @send="run(false)" @cancel="estimate=null">
        <p class="tp-fine">At most about {{ fmt(estimate.run.estimated_input_tokens) }} tokens to {{ estimate.run.model }}.</p>
      </ai-confirm>
      <div v-if="brief" aria-live="polite" class="ai-brief-body">
        <p>{{ brief.summary }}</p>
        <p><span :class="['pill', matchTone(brief.description_matches)]">{{ matchLabel(brief.description_matches) }}</span></p>
        <template v-if="brief.capabilities.length"><h4>What it can do</h4>
          <p v-for="(c,i) in brief.capabilities" :key="'c'+i" class="tp-fine"><b>{{ c.kind }}</b>: {{ c.text }} <span class="tp-mono">{{ c.file }}</span> <q class="tp-mono">{{ c.quote }}</q></p></template>
        <template v-if="brief.claims.length"><h4>Changes</h4>
          <p v-for="(c,i) in brief.claims" :key="'k'+i" class="tp-fine">{{ c.text }} <span class="tp-mono">{{ c.file }}</span> <q class="tp-mono">{{ c.quote }}</q></p></template>
        <template v-if="brief.mismatches.length"><h4>Not in the description</h4>
          <p v-for="(c,i) in brief.mismatches" :key="'m'+i" class="tp-fine">{{ c.text }} <span class="tp-mono">{{ c.file }}</span> <q class="tp-mono">{{ c.quote }}</q></p></template>
        <template v-if="brief.finding_opinions.length"><h4>Second opinion on risk findings</h4>
          <p v-for="o in brief.finding_opinions" :key="'o'+o.index" class="tp-fine">Finding {{ o.index + 1 }} ({{ o.finding_severity }} {{ o.finding_kind }}): {{ opinionLabel(o.opinion) }}. {{ o.why }}</p></template>
        <p class="tp-fine"><span v-if="brief.dropped_unquoted">{{ brief.dropped_unquoted }} claim(s) dropped because their quote is not in the files. </span>{{ brief.notes[0] }} {{ brief.run.model }}.</p>
      </div>
    </section>`,
  };
  window.Jackfield.register((app) => {
    app.component("ai-copy-brief", AiCopyBrief);
    app.component("trial-stats", TrialStats);
    app.component("ai-compare", AiCompare);
    app.component("ai-briefing", AiBriefing);
  });
})();
